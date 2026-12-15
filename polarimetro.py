# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "numpy>=1.26",
#     "opencv-python>=4.9",
#     "pytest>=8.0",
# ]
# ///
"""Polarimetro de imagen para camaras Thorlabs DCx e IDS uEye.

Arma la imagen de polarizacion pixel a pixel midiendo los cuatro parametros de
Stokes con el metodo clasico de Goldstein, "Polarized Light", cap. 6
(Measurement of the Stokes Polarization Parameters).

La capa de camara, el guardado y el estilo de la interfaz salen de camara.py;
aca esta solo la polarimetria.

    uv run polarimetro.py                interfaz grafica
    uv run polarimetro.py --self-test    tests

TEORIA
------
Con el haz atravesando primero un retardador de retardancia phi (eje rapido a
0 grados) y despues un analizador lineal a angulo theta, la intensidad que
llega al sensor es

    I(theta, phi) = 1/2 [S0 + S1 cos(2 theta)
                            + S2 sin(2 theta) cos(phi)
                            + S3 sin(2 theta) sin(phi)]

que es la ecuacion (6-6) de Goldstein. El orden importa: el cuarto de onda va
ANTES del polarizador en el camino del haz. Al reves, el analizador dejaria
pasar luz ya linealmente polarizada y el retardador no podria convertir la
componente circular en algo medible: S3 se volveria invisible.

De esa ecuacion salen las cuatro medidas clasicas (PASOS_ESTATICO): tres con el
cuarto de onda fuera (phi = 0) y el analizador a 0, 45 y 90 grados, y una cuarta
con la lamina puesta a 0 grados (phi = delta) y el analizador a 45. La inversion
es directa y exacta, sin ajuste ni minimos cuadrados:

    S0 = I1 + I3        S1 = I1 - I3        S2 = 2 I2 - S0
    S3 = (2 I4 - S0 - S2 cos(delta)) / sin(delta)

Con un cuarto de onda exacto (delta = 90) queda la forma de Goldstein,
S3 = 2 I4 - S0. Con cualquier otro delta la cuarta medida trae tambien S2
(I4 = [S0 + S2 cos(delta) + S3 sin(delta)] / 2), y se resta; tomar S3 = 2 I4 - S0 con otro
delta sesga S3 en S2 cos(delta) + S3 (sin(delta) - 1). Solo falla si sin(delta) = 0
(onda completa o media onda): la lamina no convierte la luz circular en lineal y
S3 no se ve.

METODO DINAMICO
---------------
El polarizador queda fijo a 0 grados y el cuarto de onda gira: en la toma k su eje
rapido esta a theta_k. Del producto de Mueller polarizador(0) x retardador(theta, delta)
sale la modulacion (Goldstein, cap. 6, cuarto de onda rotante, con delta general):

    I(theta) = 1/2 [ S0 + S1 (1 + cos d)/2
                        + S1 (1 - cos d)/2 cos(4 theta)
                        + S2 (1 - cos d)/2 sin(4 theta)
                        - S3 sin d sin(2 theta) ]

Con delta = 90 son las sumas de Fourier del libro (A - B sin 2t + C cos 4t + D sin 4t,
con S0 = A - C, S1 = 2C, S2 = 2D, S3 = B). Con otro delta cada armonico se escala:
el de 4 theta lleva (1 - cos d)/2 en vez de 1/2, el de 2 theta lleva sin d, y la
constante mezcla S0 con S1.

El usuario elige cuantas tomas N, el angulo inicial y el recorrido (360 o 180
grados); los angulos son inicio + k * recorrido / N, contados de nuevo desde 0 al
pasar de 360. Los Stokes salen por minimos cuadrados sobre las N tomas con la fila
exacta de Mueller de cada toma, que con pasos iguales y delta = 90 coincide con las
sumas de Fourier del libro. No todo N sirve: sobre 360 grados fallan 4, 6 y 8 tomas,
porque el termino en 4 theta se confunde con los otros; la interfaz lo comprueba y
sugiere el valor valido mas cercano.

RETARDO ARBITRARIO
------------------
Los dos metodos aceptan cualquier retardo delta (cualquier numero real; solo cuenta
delta modulo 360), siempre que se conozca. Que valores sirven lo dicen las
amplificaciones del ruido respecto a un cuarto de onda exacto
(amplificaciones_de_retardo):

    S3, dinamico:              1 / |sin d|        (se pierde en d = 0, 180, 360)
    S3, estatico:              sqrt(1 - 2c/3 + c^2) / |sin d|, c = cos d
                               (arrastra el ruido de las otras tres fotos; peor sobre 90)
    S1 y S2, dinamico:         1 / (1 - cos d)    (se pierden en d = 0 y 360)
    S0, dinamico:              sqrt((1 + 2 k^2) / 3), k = (1 + cos d) / (1 - cos d)
                               (la constante se mezcla con S1; crece cerca de d = 0)

Con AMPLIFICACION_AVISO = 2 el estatico rinde bien entre 32 y 135 grados (y 225 a
328), el dinamico entre 66 y 150 (y 210 a 294); aviso_de_retardo avisa fuera de eso,
y problema_de_retardo rechaza lo que no se puede invertir. d = 180 (media onda)
mide S0, S1 y S2 pero no S3; d = 0 o 360 (sin retardo) no mide nada mas que S0 + S1.
delta y 360 - delta se distinguen solo por el signo de S3 (el eje rapido vs el lento).

CALIBRACION
-----------
Cada foto de una serie es una combinacion lineal de los Stokes: I = W S. Los dos
metodos usan la W de elementos ideales (con el retardo nominal que se escribe); el
modo de calibracion la mide mandando estados conocidos (leidos con un polarimetro
de punto de referencia) y ajustando I_k = a_k W s_k con la potencia a_k de cada
estado libre. La W medida se guarda y se aplica a las medidas con la misma serie, y
absorbe el retardo real sea cual sea; ademas se estima ese retardo (en el dinamico,
tambien los desfases de los ejes) y se avisa si cae en una zona donde el metodo no
sirve.
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from camara import (CYBER, TEXTO_DETECTAR, CapturaCancelada, Camera, ColaAjustes, Config,
                    DRIVERS, FORMATOS, Promedio, UC480Error, _aplicar_estilo,
                    _enganchar_consola, _ppm, abrir_ajustes,
                    accion_instalar_drivers, apply_dark, avisar_sin_camara, avisos_no_lineales,
                    describir_camara, detectar_camaras, ficha_camara, guardar_ultimos,
                    espera_hasta_proximo, imagen_de_pantalla, load_dark, open_camera,
                    panel_con_scroll, pedir_autoluz,
                    procesar_ajustes, restaurar_ultimos, save_frame_as, texto_ganancias, texto_negro)


@dataclass(frozen=True)
class Paso:
    """Una de las medidas de la serie: como poner los elementos y que mide."""

    n: int
    qwp: str            # posicion del cuarto de onda
    analizador: float   # angulo del polarizador lineal, en grados
    formula: str        # que combinacion de Stokes entrega


RETARDO_QWP = 90.0              # el cuarto de onda ideal; cualquier otro retardo se declara

# Calidad del retardo. Cuanto se multiplica el ruido de un parametro de Stokes
# respecto a un cuarto de onda exacto (amplificaciones_de_retardo): pasado el primer
# umbral se avisa, pasado el segundo el aviso es grave. Por debajo de SENO_MIN el
# retardo es media onda u onda completa y S3 sencillamente no se puede medir.
AMPLIFICACION_AVISO = 2.0
AMPLIFICACION_GRAVE = 10.0
SENO_MIN = 1e-3


def pasos_estaticos(retardo_deg: float = RETARDO_QWP) -> tuple[Paso, ...]:
    """Las cuatro medidas clasicas con una lamina de retardo delta.

    El cuarto de onda va antes del analizador; en las tres primeras medidas no
    participa (se retira del camino). La cuarta, con la lamina puesta y el eje
    rapido a 0 grados, entrega I4 = (S0 + S2 cos d + S3 sin d) / 2.
    """
    c = round(float(np.cos(np.deg2rad(retardo_deg))), 4) + 0.0     # + 0.0 quita el -0.0
    s = round(float(np.sin(np.deg2rad(retardo_deg))), 4) + 0.0
    if c == 0.0 and s == 1.0:
        i4 = "I4 = (S0 + S3)/2"
    else:
        i4 = f"I4 = (S0 {c:+.4f} S2 {s:+.4f} S3)/2"
    return (Paso(1, "fuera", 0.0, "I1 = (S0 + S1)/2"),
            Paso(2, "fuera", 45.0, "I2 = (S0 + S2)/2"),
            Paso(3, "fuera", 90.0, "I3 = (S0 - S1)/2"),
            Paso(4, "puesto, eje rapido a 0 deg", 45.0, i4))


PASOS_ESTATICO = pasos_estaticos(RETARDO_QWP)


def serie_compatible(foto: np.ndarray, previas: list[np.ndarray]) -> bool:
    """Las cuatro fotos de una serie se restan pixel a pixel: deben medir lo mismo."""
    return all(foto.shape == m.shape for m in previas)


def amplificaciones_de_retardo(retardo_deg: float, metodo: str = "dinamico"
                               ) -> tuple[float, float, float]:
    """(S3, S1 y S2, S0): cuanto se multiplica el ruido blanco de las fotos frente a delta = 90.

    Dinamico, con tomas a pasos iguales: cada armonico de la modulacion se estima con
    ruido propio e independiente, y el factor sale de lo que lo escala:

      S3     |sin d|, el armonico de 2 theta: factor 1 / |sin d|
      S1, S2 el armonico de 4 theta lleva (1 - cos d)/2 contra 1/2 del cuarto de
             onda: factor 1 / (1 - cos d)
      S0     sale de la constante menos S1 (1 + cos d)/2, asi que arrastra el ruido
             de S1: factor sqrt((1 + 2 k^2) / 3) con k = (1 + cos d) / (1 - cos d)

    Estatico: S0, S1 y S2 salen de las medidas sin lamina y no cambian. S3 =
    (2 I4 - (1 - c)(I1 + I3) - 2 c I2) / s, con c = cos d y s = sin d, arrastra el
    ruido de las otras tres fotos: factor sqrt(1 - 2c/3 + c^2) / |s|. No es simetrico
    respecto de 90: rinde peor por encima.

    Infinito si el parametro no se ve.
    """
    d = np.deg2rad(retardo_deg)
    seno, c = abs(float(np.sin(d))), float(np.cos(d))
    inv = lambda x: 1.0 / x if x > 1e-12 else float("inf")      # noqa: E731
    if metodo == "estatico":
        a3 = float(np.sqrt(1.0 - 2.0 * c / 3.0 + c * c)) * inv(seno)
        return a3, 1.0, 1.0
    if 1.0 - c <= 1e-12:
        return inv(seno), float("inf"), float("inf")
    k = (1.0 + c) / (1.0 - c)
    return inv(seno), inv(1.0 - c), float(np.sqrt((1.0 + 2.0 * k * k) / 3.0))


def rangos_de_retardo(metodo: str = "dinamico") -> tuple[tuple[float, float], ...]:
    """Intervalos de delta (grados, 0..360) donde el ruido no pasa de AMPLIFICACION_AVISO."""
    a = AMPLIFICACION_AVISO
    if metodo == "estatico":
        # sqrt(1 - 2c/3 + c^2) / sqrt(1 - c^2) <= a  <=>  (1 + a^2) c^2 - 2c/3 + 1 - a^2 <= 0
        disc = float(np.sqrt((1.0 / 3.0) ** 2 - (1.0 + a * a) * (1.0 - a * a)))
        c_alto = ((1.0 / 3.0) + disc) / (1.0 + a * a)
        c_bajo = ((1.0 / 3.0) - disc) / (1.0 + a * a)
        lo = float(np.degrees(np.arccos(min(c_alto, 1.0))))
        hi = float(np.degrees(np.arccos(max(c_bajo, -1.0))))
        return ((lo, hi), (360.0 - hi, 360.0 - lo))
    s = float(np.degrees(np.arcsin(1.0 / a)))                  # |sin d| >= 1/a
    # S1 y S2: cos d <= 1 - 1/a. S0: k <= sqrt((3 a^2 - 1) / 2), y k = (1 + c) / (1 - c)
    k = float(np.sqrt((3.0 * a * a - 1.0) / 2.0))
    c = min(1.0 - 1.0 / a, (k - 1.0) / (k + 1.0))
    c = float(np.degrees(np.arccos(c)))
    return ((c, 180.0 - s), (180.0 + s, 360.0 - c))


def problema_de_retardo(retardo_deg: float, metodo: str = "dinamico") -> str:
    """Vacio si el retardo permite medir S0..S3; si no, por que no se puede invertir."""
    if not np.isfinite(retardo_deg):
        return "el retardo tiene que ser un numero"
    if abs(float(np.sin(np.deg2rad(retardo_deg)))) < SENO_MIN:
        modo = "onda completa" if np.cos(np.deg2rad(retardo_deg)) > 0 else "media onda"
        return (f"un retardo de {retardo_deg:g} grados es de {modo}: la lamina no convierte "
                "la luz circular en lineal y S3 no se puede medir")
    return ""


def aviso_de_retardo(retardo_deg: float, metodo: str = "dinamico") -> str:
    """Vacio si el retardo rinde bien; si no, que parametro pierde y en que rango sirve.

    Es un aviso y no un error: con la lamina conocida todavia se mide, pero el ruido
    de la camara se multiplica por el factor que se informa.
    """
    if problema_de_retardo(retardo_deg, metodo):
        return ""
    a3, a12, a0 = amplificaciones_de_retardo(retardo_deg, metodo)
    peor = max(a3, a12, a0)
    tope = AMPLIFICACION_AVISO * (1.0 + 1e-9)      # sin(30) en coma flotante sale 0.5000000000000001
    if peor <= tope:
        return ""
    partes = []
    if a3 > tope:
        partes.append(f"S3 con ruido x{a3:.1f}")
    if max(a12, a0) > tope:
        partes.append(f"S1 y S2 con ruido x{a12:.1f} y S0 con x{a0:.1f}")
    rangos = " o ".join(f"{lo:.0f} a {hi:.0f}" for lo, hi in rangos_de_retardo(metodo))
    grave = "¡retardo casi inservible! " if peor > AMPLIFICACION_GRAVE else "Retardo fuera de rango: "
    return (f"{grave}con {retardo_deg:g} grados quedan {', '.join(partes)}. "
            f"El metodo {metodo} rinde bien de {rangos} grados.")


def intensidad_teorica(stokes, theta_deg: float, phi_deg: float) -> np.ndarray:
    """I(theta, phi) de Goldstein (6-6). Se usa para verificar la inversion."""
    s0, s1, s2, s3 = (np.asarray(c, dtype=np.float64) for c in stokes)
    th, ph = np.deg2rad(theta_deg), np.deg2rad(phi_deg)
    return 0.5 * (s0 + s1 * np.cos(2 * th)
                  + s2 * np.sin(2 * th) * np.cos(ph)
                  + s3 * np.sin(2 * th) * np.sin(ph))


def aviso_de_offset(negro: int, dark) -> str:
    """El nivel de negro entra en las cuatro fotos: sin dark, S0 sube y el DOP baja."""
    if negro and dark is None:
        return (f"Nivel de negro {negro} sin dark frame: S0 y DOP quedan sesgados. "
                "Captura uno en Camara con la tapa puesta y reabre este programa.")
    return ""


def stokes_desde_intensidades(i1, i2, i3, i4, retardo_deg: float = RETARDO_QWP) -> np.ndarray:
    """Invierte las cuatro medidas clasicas a (S0, S1, S2, S3).

    Acepta escalares o imagenes completas; con imagenes devuelve un array
    (4, alto, ancho) y la cuenta sale por pixel, que es la imagen de
    polarizacion. La cuarta medida es I4 = (S0 + S2 cos d + S3 sin d) / 2, asi que
    S3 = (2 I4 - S0 - S2 cos d) / sin d; con d = 90 es la forma de Goldstein
    S3 = 2 I4 - S0. Con sin d = 0 no hay S3 y se levanta ValueError.
    """
    problema = problema_de_retardo(retardo_deg, "estatico")
    if problema:
        raise ValueError(problema)
    i1, i2, i3, i4 = (np.asarray(v, dtype=np.float64) for v in (i1, i2, i3, i4))
    d = np.deg2rad(retardo_deg)
    s0 = i1 + i3
    s2 = 2.0 * i2 - s0
    return np.stack([s0, i1 - i3, s2, (2.0 * i4 - s0 - np.cos(d) * s2) / np.sin(d)])


def cuarta_medida_sin_circular(i1, i2, i3, retardo_deg: float = RETARDO_QWP) -> np.ndarray:
    """La I4 que daria un haz sin S3, para mostrar la parte lineal con tres medidas.

    Con S3 = 0 la cuarta medida es (S0 + S2 cos d) / 2: con d = 90 es (I1 + I3) / 2,
    pero con otro retardo todavia lleva S2.
    """
    i1, i2, i3 = (np.asarray(v, dtype=np.float64) for v in (i1, i2, i3))
    s0 = i1 + i3
    return 0.5 * (s0 + np.cos(np.deg2rad(retardo_deg)) * (2.0 * i2 - s0))


# --- metodo dinamico: cuarto de onda rotante y polarizador lineal fijo ---------
# Goldstein, Polarized Light, cap. 6. La lamina gira y el polarizador queda fijo
# a 0 grados, siempre en el orden luz -> lamina -> polarizador -> camara. Con el
# eje rapido a theta y retardo de 90 grados:
#     I(theta) = 1/2 [A - B sin 2theta + C cos 4theta + D sin 4theta]
#     S0 = A - C,  S1 = 2C,  S2 = 2D,  S3 = B
# Con retardo d cualquiera, de la fila de Mueller (ver el docstring del modulo):
#     A = S0 + S1 (1 + cos d)/2     B = S3 sin d
#     C = S1 (1 - cos d)/2          D = S2 (1 - cos d)/2
# En vez de las sumas de Fourier se resuelve por minimos cuadrados con la fila de
# Mueller de cada toma: con pasos iguales y d = 90 da lo mismo que las sumas, y
# ademas admite cualquier retardo conocido y series incompletas.

RECORRIDOS = (360.0, 180.0)     # grados que gira la lamina en toda la serie
COND_MAX = 1e6                  # por encima, las tomas no separan los cuatro Stokes


def mueller_polarizador(theta_deg: float) -> np.ndarray:
    """Polarizador lineal ideal con el eje de transmision a theta (Goldstein 4-?)."""
    c, s = np.cos(np.deg2rad(2 * theta_deg)), np.sin(np.deg2rad(2 * theta_deg))
    return 0.5 * np.array([[1, c, s, 0],
                           [c, c * c, c * s, 0],
                           [s, c * s, s * s, 0],
                           [0, 0, 0, 0]], dtype=np.float64)


def mueller_retardador(theta_deg: float, retardo_deg: float) -> np.ndarray:
    """Retardador lineal con el eje rapido a theta y retardo delta."""
    c, s = np.cos(np.deg2rad(2 * theta_deg)), np.sin(np.deg2rad(2 * theta_deg))
    cd, sd = np.cos(np.deg2rad(retardo_deg)), np.sin(np.deg2rad(retardo_deg))
    return np.array([[1, 0, 0, 0],
                     [0, c * c + cd * s * s, (1 - cd) * c * s, -sd * s],
                     [0, (1 - cd) * c * s, s * s + cd * c * c, sd * c],
                     [0, sd * s, -sd * c, cd]], dtype=np.float64)


def fila_dinamica(theta_deg: float, retardo_deg: float = RETARDO_QWP) -> np.ndarray:
    """Lo que ve la camara en una toma: I = fila . S, con la lamina antes del polarizador."""
    return (mueller_polarizador(0.0) @ mueller_retardador(theta_deg, retardo_deg))[0]


def angulos_dinamicos(n_tomas: int, inicio_deg: float = 0.0,
                      recorrido_deg: float = 360.0) -> np.ndarray:
    """El angulo de la lamina en cada toma: pasos iguales, de vuelta a 0 al pasar 360."""
    if n_tomas < 1:
        raise ValueError("hace falta al menos una toma")
    paso = recorrido_deg / n_tomas
    return (inicio_deg + paso * np.arange(n_tomas)) % 360.0


def matriz_dinamica(angulos_deg, retardo_deg: float = RETARDO_QWP) -> np.ndarray:
    """Una fila por toma: de los cuatro Stokes a la intensidad medida."""
    return np.array([fila_dinamica(t, retardo_deg) for t in np.atleast_1d(angulos_deg)])


def tomas_validas_cercanas(n: int, recorrido_deg: float, inicio_deg: float = 0.0,
                           retardo_deg: float = RETARDO_QWP) -> int:
    """El numero de tomas que sirve mas cercano a n, para sugerirlo.

    No hay un minimo a partir del cual todo sirve: sobre 360 grados fallan 4, 6 y 8
    pero 5 y 7 sirven, porque el termino en 4 theta se pliega sobre los otros.
    """
    for d in range(0, 361):
        for m in (n + d, n - d):
            if m >= 4 and not problema_de_tomas(
                    angulos_dinamicos(m, inicio_deg, recorrido_deg), retardo_deg):
                return m
    raise ValueError("ningun numero de tomas sirve con ese retardo")


def problema_de_tomas(angulos_deg, retardo_deg: float = RETARDO_QWP) -> str:
    """Vacio si las tomas alcanzan para separar S0..S3; si no, el motivo.

    Con pasos iguales sobre 360 grados el termino en 4 theta da cuatro vueltas: con
    8 tomas de 45 grados sin 4theta es 0 en todas y S2 no se puede medir.
    """
    problema = problema_de_retardo(retardo_deg, "dinamico")
    if problema:
        return problema
    w = matriz_dinamica(angulos_deg, retardo_deg)
    if len(w) < 4:
        return f"con {len(w)} tomas no alcanza: hacen falta al menos 4"
    sv = np.linalg.svd(w, compute_uv=False)
    if sv[-1] <= sv[0] / COND_MAX:
        return ("con esos angulos hay parametros de Stokes que no se distinguen: "
                "las tomas caen en simetrias de la lamina")
    return ""


def stokes_dinamico(intensidades, angulos_deg,
                    retardo_deg: float = RETARDO_QWP) -> tuple[np.ndarray, np.ndarray]:
    """(S0..S3, residuo relativo) a partir de las tomas, pixel a pixel.

    intensidades es una secuencia de escalares o imagenes, una por angulo. El
    residuo es la raiz del error cuadratico medio del ajuste dividida por S0: si
    las tomas siguen el modelo es casi 0, y crece si un angulo quedo mal puesto,
    la luz vario o algo se movio entre tomas.
    """
    problema = problema_de_tomas(angulos_deg, retardo_deg)
    if problema:
        raise ValueError(problema)
    return stokes_con_matriz(intensidades, matriz_dinamica(angulos_deg, retardo_deg))


def stokes_con_matriz(intensidades, w) -> tuple[np.ndarray, np.ndarray]:
    """(S0..S3, residuo) invirtiendo I = W S por minimos cuadrados, pixel a pixel.

    W tiene una fila por foto: la del modelo ideal o la medida al calibrar.
    """
    w = np.asarray(w, dtype=np.float64)
    datos = np.stack([np.asarray(i, dtype=np.float64) for i in intensidades])
    if len(datos) != len(w):
        raise ValueError(f"hay {len(datos)} fotos y la matriz tiene {len(w)} filas")
    forma = datos.shape[1:]
    planos = datos.reshape(len(w), -1)
    stokes = np.linalg.pinv(w) @ planos
    resto = planos - w @ stokes
    rms = np.sqrt(np.mean(resto ** 2, axis=0))
    # S0 pasado a intensidad: una W calibrada trae su propia escala, y sin esto el
    # residuo saldria multiplicado por ella. Con la W ideal (columna S0 = 1/2) no cambia.
    s0 = stokes[0] * 2.0 * float(np.mean(w[:, 0]))
    with np.errstate(invalid="ignore", divide="ignore"):
        residuo = np.nan_to_num(rms / np.where(np.abs(s0) < 1e-12, np.nan, s0))
    return stokes.reshape((4, *forma)), residuo.reshape(forma)


def pasos_dinamicos(angulos_deg) -> tuple[Paso, ...]:
    """La serie como pasos de la guia: la lamina a cada angulo, el polarizador fijo."""
    return tuple(Paso(k + 1, f"eje rapido a {t:.1f} deg", 0.0, f"I{k + 1} = I(theta = {t:.1f} deg)")
                 for k, t in enumerate(angulos_deg))


def parametros(stokes) -> dict[str, np.ndarray]:
    """Grado de polarizacion, azimut y elipticidad a partir de Stokes.

    Formulas de Goldstein cap. 5. El azimut psi queda en 0..180 grados (una
    elipse orientada a 10 y a 190 grados es la misma) y la elipticidad chi en
    -45..45, con el signo dando el sentido de giro.
    """
    s0, s1, s2, s3 = (np.asarray(c, dtype=np.float64) for c in stokes)
    # Donde no llego luz, S0 es 0 y el cociente no esta definido: se informa 0
    # en vez de un nan que despues contamina la imagen entera.
    seguro = np.where(np.abs(s0) < 1e-12, np.nan, s0)
    lineal = np.sqrt(s1 ** 2 + s2 ** 2)
    total = np.sqrt(s1 ** 2 + s2 ** 2 + s3 ** 2)
    with np.errstate(invalid="ignore", divide="ignore"):
        dop = np.nan_to_num(total / seguro)
        dolp = np.nan_to_num(lineal / seguro)
        docp = np.nan_to_num(s3 / seguro)
        azimut = np.rad2deg(0.5 * np.arctan2(s2, s1)) % 180.0
        elipticidad = np.rad2deg(
            0.5 * np.arcsin(np.clip(np.nan_to_num(s3 / np.where(total < 1e-12, np.nan, total)),
                                    -1.0, 1.0)))
    return {"S0": s0, "S1": s1, "S2": s2, "S3": s3, "DOP": dop, "DOLP": dolp,
            "DOCP": docp, "azimut": azimut, "elipticidad": np.nan_to_num(elipticidad)}


def imagen_falso_color(p: dict[str, np.ndarray]) -> np.ndarray:
    """Mapa de polarizacion en color: tono = azimut, saturacion = DOLP, valor = S0.

    Es la representacion habitual: el color dice en que direccion vibra la luz
    y cuan saturado esta dice cuanto de esa luz esta polarizada. Devuelve BGR
    de 8 bits, listo para mostrar o guardar como PNG.
    """
    import cv2
    azimut, dolp, s0 = p["azimut"], p["DOLP"], p["S0"]
    tope = float(np.nanmax(s0)) if np.isfinite(s0).any() else 0.0
    valor = np.zeros_like(s0) if tope <= 0 else np.clip(s0 / tope, 0, 1)
    hsv = np.stack([
        (azimut % 180.0).astype(np.uint8),                  # OpenCV usa 0..179
        (np.clip(dolp, 0, 1) * 255).astype(np.uint8),
        (valor * 255).astype(np.uint8),
    ], axis=-1)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def elipse_puntos(s1: float, s2: float, s3: float, n: int = 181) -> np.ndarray:
    """Puntos (x, y) de la elipse de polarizacion de un pixel.

    Goldstein cap. 3: la elipse queda fijada por el azimut psi y la elipticidad
    chi. Los semiejes salen de A^2 + B^2 = Ipol junto con B/A = |tan chi|, y el
    signo de S3 da el sentido de giro, que es lo que distingue una elipse
    derecha de su espejo izquierdo.
    """
    import math
    ip = math.sqrt(s1 * s1 + s2 * s2 + s3 * s3)
    if ip <= 0:
        return np.zeros((n, 2))
    psi = 0.5 * math.atan2(s2, s1)
    chi = 0.5 * math.asin(max(-1.0, min(1.0, s3 / ip)))
    a, b = math.sqrt(ip) * math.cos(chi), math.sqrt(ip) * math.sin(abs(chi))
    t = np.linspace(0.0, 2.0 * np.pi, n)
    x, y = a * np.cos(t), b * np.sin(t) * (1.0 if s3 >= 0 else -1.0)
    return np.stack([x * math.cos(psi) - y * math.sin(psi),
                     x * math.sin(psi) + y * math.cos(psi)], axis=1)


# Clases del mapa de estados, en orden de codigo. El color va en BGR, que es lo
# que espera cv2 y lo que dibuja el visor.
ESTADOS_CLASES = (
    ("sin señal", (25, 25, 25)),
    ("sin polarizar", (110, 110, 110)),
    ("lineal 0 (H)", (60, 60, 255)),
    ("lineal 45", (60, 170, 255)),
    ("lineal 90 (V)", (60, 255, 120)),
    ("lineal 135", (255, 190, 60)),
    ("eliptica der.", (255, 80, 220)),
    ("eliptica izq.", (180, 80, 255)),
    ("circular der.", (60, 255, 255)),
    ("circular izq.", (255, 255, 90)),
)

# Umbrales de lectura, no de fisica: la polarizacion es un continuo y estos
# cortes solo sirven para ponerle nombre. Se declaran aca para que se vean.
UMBRAL_SENAL = 0.05      # fraccion de S0 maximo por debajo de la cual no hay dato
UMBRAL_DOP = 0.15        # debajo de esto se lee como no polarizada
UMBRAL_LINEAL = 10.0     # |chi| menor: se lee como lineal
UMBRAL_CIRCULAR = 35.0   # |chi| mayor: se lee como circular
UMBRAL_RESIDUO = 0.05    # residuo del ajuste dinamico (fraccion de S0) que se marca


def clasificar(p: dict[str, np.ndarray]) -> np.ndarray:
    """Codigo de ESTADOS_CLASES para cada pixel.

    Primero descarta los pixeles sin señal: con S0 en el piso, el DOP es un
    cociente de ruido y clasificarlos seria inventar. Despues separa por grado
    de polarizacion, por elipticidad y, dentro de lo lineal, por banda de
    azimut de +-22.5 grados alrededor de 0, 45, 90 y 135.
    """
    s0 = np.asarray(p["S0"], dtype=np.float64)
    dop = np.asarray(p["DOP"], dtype=np.float64)
    chi = np.abs(np.asarray(p["elipticidad"], dtype=np.float64))
    azim = np.asarray(p["azimut"], dtype=np.float64)
    derecha = np.asarray(p["S3"], dtype=np.float64) >= 0

    banda = np.floor(((azim + 22.5) % 180.0) / 45.0).astype(np.int64)
    lineal = np.choose(np.clip(banda, 0, 3), [2, 3, 4, 5])
    codigo = np.where(chi < UMBRAL_LINEAL, lineal,
                      np.where(chi > UMBRAL_CIRCULAR,
                               np.where(derecha, 8, 9),
                               np.where(derecha, 6, 7)))
    codigo = np.where(dop < UMBRAL_DOP, 1, codigo)
    tope = float(np.nanmax(s0)) if np.size(s0) else 0.0
    if tope > 0:
        codigo = np.where(s0 < tope * UMBRAL_SENAL, 0, codigo)
    return codigo.astype(np.uint8)


def imagen_estados(p: dict[str, np.ndarray]) -> np.ndarray:
    """Mapa categorico del estado de polarizacion, en BGR de 8 bits.

    Mas directo de leer que el falso color: cada color es un estado con nombre,
    no un punto de un continuo que hay que interpretar.
    """
    paleta = np.array([color for _, color in ESTADOS_CLASES], dtype=np.uint8)
    return paleta[clasificar(p)]


# --- esfera de Poincare --------------------------------------------------------
# Cada estado de polarizacion es un punto (S1, S2, S3) / S0 de la esfera unidad: los
# polos son circular derecha (S3 > 0) e izquierda, el ecuador son los lineales y un
# estado parcialmente polarizado cae adentro, a distancia DOP del centro. Hay dos
# lecturas: el estado promedio del haz (un punto) y la distribucion de los pixeles
# (una nube), que dice cuanto varia la polarizacion dentro del haz y cuanto ruido hay.

FRACCION_HAZ_ESFERA = 0.2       # del pico del haz: por debajo ya es fondo y no promedia
DOP_MIN_DISPERSION = 0.2        # con menos DOP en el promedio, su direccion no sirve de referencia
MAX_PUNTOS_ESFERA = 40000       # la nube se submuestrea: mas puntos no cambian lo que se ve
VISTA_ESFERA = (-35.0, 20.0)    # azimut y elevacion de la camara al abrir, en grados
ZOOM_ESFERA = (0.5, 8.0)        # limites del acercamiento: 1 es la esfera entera en el cuadro


def mascara_del_haz(s0, fraccion: float = FRACCION_HAZ_ESFERA) -> np.ndarray:
    """Los pixeles donde vive el haz, para no promediar el fondo negro.

    Se suaviza S0 (el ruido de un pixel no debe abrir ni cerrar la mascara), se toma
    como pico un percentil alto y no el maximo (un pixel caliente no manda), y se queda
    con la region conectada mas grande por encima de la fraccion del pico.
    """
    import cv2
    s0 = np.nan_to_num(np.asarray(s0, dtype=np.float64))
    if s0.ndim != 2 or s0.size == 0:
        raise ValueError("S0 tiene que ser una imagen")
    suave = cv2.blur(s0, (5, 5))
    pico = float(np.percentile(suave, 99.9))
    if pico <= 0:
        return np.zeros(s0.shape, dtype=bool)
    candidatos = ((suave >= fraccion * pico) & (s0 > 0)).astype(np.uint8)
    n, etiquetas, stats, _ = cv2.connectedComponentsWithStats(candidatos, connectivity=8)
    if n <= 1:
        return np.zeros(s0.shape, dtype=bool)
    mayor = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return etiquetas == mayor


def puntos_en_esfera(p: dict[str, np.ndarray], mascara, max_puntos: int = MAX_PUNTOS_ESFERA,
                     semilla: int = 0) -> np.ndarray:
    """(K, 3): (S1, S2, S3) / S0 de los pixeles de la mascara, submuestreado a max_puntos.

    Se divide por S0 y no por la norma, asi un pixel despolarizado o ruidoso cae
    adentro de la esfera y uno con DOP > 1 (fotos incoherentes) cae afuera: lo que se
    ve es lo que se midio, sin forzarlo a la superficie.
    """
    s0 = np.asarray(p["S0"], dtype=np.float64)[mascara]
    ok = s0 > 0
    pts = np.stack([np.asarray(p[k], dtype=np.float64)[mascara][ok] / s0[ok]
                    for k in ("S1", "S2", "S3")], axis=1)
    if len(pts) > max_puntos:
        pts = pts[np.random.default_rng(semilla).choice(len(pts), max_puntos, replace=False)]
    return pts


def estado_promedio(p: dict[str, np.ndarray], mascara) -> dict[str, float]:
    """El estado de polarizacion del haz entero: Stokes sumados sobre la mascara.

    Es el promedio ponderado por potencia, lo que mediria un polarimetro de punto
    que recoge todo el haz. Si la polarizacion cambia de un pixel a otro, el DOP del
    promedio baja aunque cada pixel este polarizado. Dos numeros lo separan de la
    despolarizacion real: DOP_pixeles, el DOP medio de los pixeles (ponderado por
    potencia, alto si cada pixel esta polarizado), y la dispersion, el angulo RMS entre
    los estados de los pixeles y el estado promedio (solo se define si el promedio
    conserva algo de direccion: con DOP del promedio bajo, la direccion es ruido).
    """
    mascara = np.asarray(mascara, dtype=bool)
    n = int(mascara.sum())
    if n == 0:
        raise ValueError("no hay haz: ningun pixel por encima del umbral")
    suma = np.array([float(np.sum(np.asarray(p[k], dtype=np.float64)[mascara]))
                     for k in ("S0", "S1", "S2", "S3")])
    if suma[0] <= 0:
        raise ValueError("el haz no tiene luz")
    medio = suma / suma[0]
    q = parametros(suma)
    pts = puntos_en_esfera(p, mascara, max_puntos=10 ** 9)
    norma = np.linalg.norm(pts, axis=1)
    direccion = np.linalg.norm(medio[1:])
    dop_pixeles = float(np.sqrt(np.asarray(p["S1"], dtype=np.float64)[mascara] ** 2
                                + np.asarray(p["S2"], dtype=np.float64)[mascara] ** 2
                                + np.asarray(p["S3"], dtype=np.float64)[mascara] ** 2).sum()
                        / suma[0])
    if direccion > DOP_MIN_DISPERSION and len(pts):
        u = pts[norma > 1e-12] / norma[norma > 1e-12, None]
        cos = np.clip(u @ (medio[1:] / direccion), -1.0, 1.0)
        dispersion = float(np.degrees(np.sqrt(np.mean(np.arccos(cos) ** 2)))) if len(u) else 0.0
    else:
        dispersion = float("nan")
    return {"n": n, "S0": float(suma[0]), "S1n": float(medio[1]), "S2n": float(medio[2]),
            "S3n": float(medio[3]), "DOP": float(q["DOP"]), "azimut": float(q["azimut"]),
            "elipticidad": float(q["elipticidad"]), "dispersion_deg": dispersion,
            "DOP_pixeles": dop_pixeles,
            "fraccion_imagen": n / mascara.size}


def _rotar_esfera(v, azimut_deg: float, elevacion_deg: float) -> np.ndarray:
    """Gira puntos de la esfera para mirarlos desde otro lado.

    Primero alrededor de S3 (azimut) y despues inclinando (elevacion). Salida: x hacia
    la derecha de la pantalla, z hacia arriba, y la profundidad (y < 0 = cara que mira
    al observador). Con azimut 0 y elevacion 0, S1 queda a la derecha y S3 arriba.
    """
    a, e = np.deg2rad(azimut_deg), np.deg2rad(elevacion_deg)
    ca, sa, ce, se = np.cos(a), np.sin(a), np.cos(e), np.sin(e)
    v = np.asarray(v, dtype=np.float64)
    x1, y1, z1 = ca * v[..., 0] - sa * v[..., 1], sa * v[..., 0] + ca * v[..., 1], v[..., 2]
    return np.stack([x1, ce * y1 - se * z1, se * y1 + ce * z1], axis=-1)


def proyectar_esfera(v, azimut_deg: float, elevacion_deg: float, tam: int,
                     zoom: float = 1.0, desplazamiento=(0.0, 0.0)):
    """(x, y, profundidad) en pixeles de una imagen tam x tam para puntos de la esfera.

    El zoom escala el radio de la esfera y el desplazamiento la mueve, en fracciones
    del lado de la imagen (0.1 = un decimo hacia la derecha / abajo). Profundidad < 0:
    la cara que mira al observador.
    """
    r = _rotar_esfera(v, azimut_deg, elevacion_deg)
    radio = tam * 0.36 * zoom
    cx = tam / 2.0 + desplazamiento[0] * tam
    cy = tam / 2.0 + desplazamiento[1] * tam
    return cx + radio * r[..., 0], cy - radio * r[..., 2], r[..., 1]


def acercar_vista(zoom: float, desplazamiento, punto, factor: float):
    """Nuevo (zoom, desplazamiento) al acercar por factor sin mover lo que esta bajo punto.

    punto es la posicion del cursor en fracciones del lado de la imagen, medida desde su
    centro: el punto de la esfera que estaba ahi sigue ahi despues del zoom, que es lo
    que se espera de la rueda del raton. El zoom se mantiene dentro de ZOOM_ESFERA.
    """
    nuevo = float(np.clip(zoom * factor, *ZOOM_ESFERA))
    f = nuevo / zoom
    dx, dy = desplazamiento
    return nuevo, (punto[0] - (punto[0] - dx) * f, punto[1] - (punto[1] - dy) * f)


def _hex_bgr(color: str) -> tuple[int, int, int]:
    return int(color[5:7], 16), int(color[3:5], 16), int(color[1:3], 16)


# Polos y ejes de la esfera: nombre en pantalla y vector.
EJES_ESFERA = (("H", (1, 0, 0)), ("V", (-1, 0, 0)), ("+45", (0, 1, 0)), ("-45", (0, -1, 0)),
               ("R", (0, 0, 1)), ("L", (0, 0, -1)))


def vista_poincare(puntos, promedio: dict | None, modo: str = "pixeles",
                   azimut_deg: float = VISTA_ESFERA[0], elevacion_deg: float = VISTA_ESFERA[1],
                   tam: int = 420, zoom: float = 1.0, desplazamiento=(0.0, 0.0)) -> np.ndarray:
    """La esfera de Poincare como imagen BGR de tam x tam.

    modo "promedio": el estado promedio del haz como un punto (adentro de la esfera si
    el DOP del promedio es menor que 1) con su proyeccion sobre la superficie.
    modo "pixeles": la nube de estados de cada pixel como densidad (mas brillante donde
    hay mas pixeles, en escala logaritmica), con la cara de atras mas tenue, y el
    promedio encima como cruz. Se dibuja con cv2 y no con matplotlib, que pesaria mucho
    en el .exe. Con zoom > 1 se ve una parte de la esfera ampliada (los puntos que quedan
    fuera del cuadro no se dibujan) y desplazamiento la corre; ver proyectar_esfera.
    """
    import cv2
    if modo not in ("promedio", "pixeles"):
        raise ValueError("el modo es 'promedio' o 'pixeles'")
    fondo = np.array(_hex_bgr(CYBER["hundido"]), dtype=np.float64)
    img = np.empty((tam, tam, 3), dtype=np.float64)
    img[:] = fondo
    radio = tam * 0.36 * zoom
    cx = tam / 2.0 + desplazamiento[0] * tam
    cy = tam / 2.0 + desplazamiento[1] * tam

    def pantalla(v):
        return proyectar_esfera(v, azimut_deg, elevacion_deg, tam, zoom, desplazamiento)

    def a_u8():
        return np.clip(img, 0, 255).astype(np.uint8)

    def circulo_maximo(eje: int) -> None:
        """Un circulo maximo, la cara de atras tenue y la de adelante mas clara."""
        t = np.linspace(0.0, 2.0 * np.pi, 181)
        c, s, z = np.cos(t), np.sin(t), np.zeros_like(t)
        pts = np.stack([(c, s, z), (c, z, s), (z, c, s)][eje], axis=1)
        x, y, prof = pantalla(pts)
        for i in range(len(t) - 1):
            frente = (prof[i] + prof[i + 1]) < 0
            color = _hex_bgr(CYBER["tenue"]) if frente else _hex_bgr(CYBER["borde"])
            cv2.line(lienzo, (int(x[i]), int(y[i])), (int(x[i + 1]), int(y[i + 1])),
                     color, 1, cv2.LINE_AA)

    lienzo = a_u8()
    cv2.circle(lienzo, (int(cx), int(cy)), int(radio), _hex_bgr(CYBER["borde"]), 1, cv2.LINE_AA)
    for eje in range(3):
        circulo_maximo(eje)
    img[:] = lienzo

    if modo == "pixeles" and puntos is not None and len(puntos):
        x, y, prof = pantalla(np.asarray(puntos, dtype=np.float64))
        ix, iy = np.rint(x).astype(int), np.rint(y).astype(int)
        dentro = (ix >= 0) & (ix < tam) & (iy >= 0) & (iy < tam)    # lo de afuera no se acumula
        ix, iy, prof = ix[dentro], iy[dentro], prof[dentro]
        capas = []
        for cara in (prof >= 0, prof < 0):          # primero la de atras, luego la de adelante
            h = np.bincount(iy[cara] * tam + ix[cara], minlength=tam * tam
                            ).reshape(tam, tam).astype(np.float64)
            capas.append(cv2.GaussianBlur(h, (0, 0), 1.6))
        tope = max(float(capas[0].max()), float(capas[1].max()), 1e-12)
        for capa, ganancia in zip(capas, (0.55, 1.0)):
            v = np.log1p(capa * (200.0 / tope)) / np.log1p(200.0)
            mapa = cv2.applyColorMap((np.clip(v, 0, 1) * 255).astype(np.uint8),
                                     cv2.COLORMAP_INFERNO).astype(np.float64)
            a = np.clip(v * 1.6, 0.0, 1.0)[..., None] * ganancia
            img[:] = img * (1.0 - a) + mapa * a
    lienzo = a_u8()

    # Ejes con nombre: los seis estados cardinales.
    for nombre, v in EJES_ESFERA:
        x, y, prof = pantalla(np.array(v, dtype=np.float64) * 1.0)
        color = _hex_bgr(CYBER["texto"] if prof < 0 else CYBER["tenue"])
        cv2.circle(lienzo, (int(x), int(y)), 3, color, -1, cv2.LINE_AA)
        xl, yl, _p = pantalla(np.array(v, dtype=np.float64) * 1.16)
        (tw, th), _b = cv2.getTextSize(nombre, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        cv2.putText(lienzo, nombre, (int(xl - tw / 2), int(yl + th / 2)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)

    if promedio is not None:
        m = np.array([promedio["S1n"], promedio["S2n"], promedio["S3n"]], dtype=np.float64)
        x, y, _p = pantalla(m)
        x0, y0, _p0 = pantalla(np.zeros(3))
        neon = _hex_bgr(CYBER["neon"])
        if modo == "promedio":
            cv2.line(lienzo, (int(x0), int(y0)), (int(x), int(y)), neon, 1, cv2.LINE_AA)
            norma = float(np.linalg.norm(m))
            if norma > 1e-9:                         # donde caeria con DOP = 1
                xs, ys, _ps = pantalla(m / norma)
                cv2.circle(lienzo, (int(xs), int(ys)), 5, neon, 1, cv2.LINE_AA)
            cv2.circle(lienzo, (int(x), int(y)), 6, _hex_bgr(CYBER["neon2"]), -1, cv2.LINE_AA)
            cv2.circle(lienzo, (int(x), int(y)), 8, (255, 255, 255), 1, cv2.LINE_AA)
        else:
            d = 6
            cv2.line(lienzo, (int(x) - d, int(y)), (int(x) + d, int(y)), neon, 2, cv2.LINE_AA)
            cv2.line(lienzo, (int(x), int(y) - d), (int(x), int(y) + d), neon, 2, cv2.LINE_AA)
    return lienzo


def texto_esfera(promedio: dict | None, n_puntos: int, modo: str) -> str:
    """Lo que acompaña a la esfera: el estado promedio y que tan repartida esta la nube."""
    if promedio is None:
        return "sin haz que mostrar"
    lineas = [f"haz: {promedio['n']} pixeles ({promedio['fraccion_imagen'] * 100:.0f}% "
              "de la imagen)",
              f"promedio: azimut {promedio['azimut']:.1f} deg   "
              f"elipticidad {promedio['elipticidad']:+.1f} deg",
              f"DOP del promedio {promedio['DOP']:.3f}   S3/S0 {promedio['S3n']:+.3f}"]
    if modo == "pixeles":
        disp = promedio["dispersion_deg"]
        lineas.append(f"DOP medio por pixel {promedio['DOP_pixeles']:.3f}   dispersion "
                      + (f"{disp:.1f} deg RMS" if np.isfinite(disp) else "n/d (DOP del promedio bajo)")
                      + f"   ({n_puntos} puntos)")
    return "\n".join(lineas)


def exportar(destino: Path, medidas: dict[int, np.ndarray], p: dict[str, np.ndarray],
             formato_fotos: str = ".npy", extra: dict | None = None) -> list[Path]:
    """Guarda las fotografias y la imagen de polarizacion.

    Las fotos van en el formato que pida el usuario. Los mapas de Stokes van
    siempre a .npz de float64: son angulos en grados y cocientes entre -1 y 1,
    que en un PNG de 8 bits se destruirian. El falso color se agrega aparte,
    como PNG, para mirar.
    """
    destino.mkdir(parents=True, exist_ok=True)
    sello = time.strftime("%Y%m%d_%H%M%S")
    escritos = []
    for n, img in sorted(medidas.items()):
        escritos.append(save_frame_as(img, destino / f"medida{n}_{sello}{formato_fotos}"))

    npz = destino / f"polarizacion_{sello}_stokes.npz"
    # extra lleva como se midio: en el dinamico, el angulo de la lamina en cada toma.
    datos = {k: np.asarray(v, dtype=np.float64) for k, v in {**p, **(extra or {})}.items()}
    np.savez_compressed(npz, **datos)
    escritos.append(npz)
    escritos.append(save_frame_as(imagen_falso_color(p).astype(np.float64),
                                  destino / f"polarizacion_{sello}_falsocolor.png"))
    return escritos


# --- calibracion con un polarimetro de referencia ------------------------------
# Cada foto de una serie es una combinacion lineal de los cuatro Stokes del haz:
# I = W S, con una fila de W por foto (la "matriz del instrumento"). El metodo
# estatico y el dinamico suponen una W ideal, sacada de los Mueller de elementos
# perfectos. Calibrar es medir la W real: se mandan estados conocidos, que mide un
# polarimetro de punto de referencia, y se ajusta W a lo que ve la camara. Asi la
# W absorbe el retardo real de la lamina, los desfases de los ejes y la extincion
# finita de los polarizadores sin tener que modelar ninguno.
#
# La potencia de cada estado no se conoce (girar el generador la cambia), asi que
# se ajusta I_k = a_k W s_k con a_k libre, por minimos cuadrados alternados. Eso
# exige estados que no dejen ambiguedad: H, V, +45 y -45 viven en un plano y con
# solo uno circular la escala de ese plano no se separa de W. Seis estados (H, V,
# +45, -45, R, L) alcanzan; problema_de_estados lo comprueba en general.

FRACCION_HAZ = 0.5        # pixeles por encima de esta fraccion del maximo: el haz
MIN_ESTADOS_CAL = 5
SV_MIN_CAL = 0.05         # valor singular relativo por debajo del cual hay ambiguedad
SATURACION = 250.0        # intensidad que ya se toma como saturada
ARCHIVO_CALIBRACION = "calibracion_polarimetro.json"

# Estados sugeridos y como armarlos con el generador. Los angulos siguen la misma
# convencion que el resto del programa: con el eje rapido a +45 sobre luz H sale
# S3 = +1 (circular derecha).
ESTADOS_SUGERIDOS = (
    ("H", "P_gen a 0 grados, sin QWP_gen"),
    ("V", "P_gen a 90 grados, sin QWP_gen"),
    ("+45", "P_gen a 45 grados, sin QWP_gen"),
    ("-45", "P_gen a 135 grados, sin QWP_gen"),
    ("R", "P_gen a 0 + QWP_gen eje rapido a +45"),
    ("L", "P_gen a 0 + QWP_gen eje rapido a -45"),
    ("eliptico", "P_gen a 0 + QWP_gen eje rapido a +22.5"),
)

PASOS_CALIBRACION = (
    ("Preparar",
     "Enciende el laser 30-60 min antes: una deriva de intensidad entre fotos se lee como "
     "polarizacion. Configura el polarimetro de referencia en 632.8 nm. En la camara: dark "
     "frame con el laser tapado, exposicion sin saturar (canal R por debajo de ~220) y la "
     "cadena lineal (sin avisos en rojo)."),
    ("Montar",
     "Laser -> atenuador -> P_gen -> QWP_gen (opcional) -> plano de referencia -> lamina del "
     "polarimetro -> polarizador fijo a 0 -> camara. El polarimetro de referencia va en el "
     "plano de referencia, en una montura abatible. Atenua con el polarizador atenuador o "
     "con filtros ND antes de P_gen, nunca con los elementos que se calibran. Inclina un "
     "poco las laminas para que las reflexiones no dejen franjas."),
    ("Ejes comunes",
     "Pon un polarizador alineado con el polarizador fijo de la camara delante del "
     "polarimetro de referencia y lee su azimut: es el desfase de azimut, que se resta a "
     "todas sus lecturas. Convencion de S3: con P_gen a 0 y QWP_gen con el eje rapido a +45, "
     "este programa llama al estado circular derecho (S3 > 0). Si el polarimetro de "
     "referencia marca S3 < 0, marca 'invertir S3'."),
    ("Por cada estado de referencia",
     "Minimo 5, recomendados 6 o 7 (H, V, +45, -45, R, L y uno eliptico). a) arma el estado "
     "con el generador; b) mide con el polarimetro de referencia y anota azimut, "
     "elipticidad y DOP; c) retira el polarimetro sin tocar nada mas; d) toma la serie "
     "completa de la camara siguiendo la guia; e) escribe la lectura y pulsa 'Guardar "
     "estado'. Si algo sale mal: 'Repetir el paso anterior' vuelve a la ultima foto, "
     "'Repetir la serie de este estado' empieza la serie de cero y 'Repetir el estado "
     "anterior' descarta el ultimo estado guardado y devuelve su lectura a los campos."),
    ("Calcular",
     "Con estados suficientes, 'Calcular calibracion' ajusta la matriz del instrumento. "
     "Compara el error en la esfera de Poincare sin y con calibracion, y la validacion "
     "cruzada (cada estado medido con una calibracion que no lo uso). Tambien estima el "
     "retardo real de la lamina (en el dinamico, ademas los desfases de los ejes) y avisa "
     "si cae donde el metodo no sirve: cerca de 0, 180 o 360 grados se pierde S3."),
    ("Validar y usar",
     "La calibracion queda guardada y se ofrece en las medidas con el mismo metodo y los "
     "mismos angulos (casilla 'Usar calibracion'). Mide un estado que no hayas usado y "
     "comparalo con el polarimetro de referencia. Si mueves algo del polarimetro, "
     "recalibra."),
)


def ruta_calibracion() -> Path:
    """Donde queda la calibracion activa, junto a la ultima sesion de la camara."""
    return Path(os.environ.get("APPDATA") or Path.home()) / "camara_jafert" / ARCHIVO_CALIBRACION


def matriz_estatica(retardo_deg: float = RETARDO_QWP) -> np.ndarray:
    """La W ideal del metodo estatico: de intensidad_teorica en los pasos de pasos_estaticos."""
    c, s = np.cos(np.deg2rad(retardo_deg)), np.sin(np.deg2rad(retardo_deg))
    return 0.5 * np.array([[1, 1, 0, 0], [1, 0, 1, 0], [1, -1, 0, 0], [1, 0, c, s]],
                          dtype=np.float64)


def matriz_nominal(metodo: str, angulos_deg=None, retardo_deg: float = RETARDO_QWP) -> np.ndarray:
    """La W ideal de cada metodo: una fila por foto, de S a intensidad."""
    if metodo == "estatico":
        return matriz_estatica(retardo_deg)
    return matriz_dinamica(angulos_deg, retardo_deg)


def retardo_de_estatico(w) -> dict[str, float]:
    """El retardo que mejor explica una W del metodo estatico (4 x 4).

    La cuarta fila de la W ideal es g/2 [1, 0, cos d, sin d]: en las columnas de S2 y
    S3 lleva (cos d, sin d) multiplicadas por la misma ganancia g, que no hace falta
    conocer porque d = atan2(W[3,3], W[3,2]). Un d negativo quiere decir que el eje
    marcado como rapido es el lento. Devuelve el retardo en (-180, 180], la ganancia g
    y la fraccion de W que el modelo de elementos ideales no explica.
    """
    w = np.asarray(w, dtype=np.float64)
    d = float(np.degrees(np.arctan2(w[3, 3], w[3, 2])))
    m = matriz_estatica(d)
    g = float(np.sum(w * m) / np.sum(m * m))
    resto = w - g * m
    return {"retardo": d, "ganancia": g,
            "residuo_modelo": float(np.linalg.norm(resto) / max(np.linalg.norm(w), 1e-300))}


def stokes_de_lectura(azimut_deg: float, elipticidad_deg: float, dop: float = 1.0,
                      desfase_deg: float = 0.0, invertir_s3: bool = False) -> np.ndarray:
    """Stokes normalizados (S0 = 1) de lo que marca el polarimetro de referencia.

    El desfase pasa sus angulos a los ejes de la camara (polarizador fijo = 0), e
    invertir_s3 corrige un fabricante que use la convencion de giro contraria.
    """
    if not 0.0 <= dop <= 1.05:
        raise ValueError("el DOP va de 0 a 1")
    if abs(elipticidad_deg) > 45.0:
        raise ValueError("la elipticidad va de -45 a 45 grados")
    psi = np.deg2rad(2.0 * (azimut_deg - desfase_deg))
    chi = np.deg2rad(2.0 * elipticidad_deg)
    s3 = dop * np.sin(chi) * (-1.0 if invertir_s3 else 1.0)
    return np.array([1.0, dop * np.cos(chi) * np.cos(psi), dop * np.cos(chi) * np.sin(psi), s3])


def intensidades_del_haz(fotos) -> tuple[np.ndarray, str]:
    """La intensidad media del haz en cada foto de una serie, y un aviso si satura.

    El polarimetro de referencia promedia todo el haz, asi que la camara se
    compara con el promedio de la misma zona: los pixeles por encima de
    FRACCION_HAZ del maximo de la serie, iguales para todas las fotos.
    """
    datos = np.stack([np.asarray(f, dtype=np.float64) for f in fotos])
    suma = datos.sum(axis=0)
    tope = float(suma.max()) if suma.size else 0.0
    if tope <= 0:
        raise ValueError("no llego luz a la camara en esta serie")
    haz = datos[:, suma >= tope * FRACCION_HAZ]
    saturados = float((haz >= SATURACION).mean())
    aviso = (f"{saturados * 100:.0f}% del haz saturado: baja la exposicion o atenua"
             if saturados > 0.01 else "")
    return haz.mean(axis=1), aviso


def problema_de_estados(estados) -> str:
    """Vacio si los estados de referencia alcanzan para calibrar; si no, el motivo."""
    s = np.atleast_2d(np.asarray(estados, dtype=np.float64))
    if len(s) < MIN_ESTADOS_CAL:
        return f"con {len(s)} estados no alcanza: hacen falta al menos {MIN_ESTADOS_CAL}"
    sv = np.linalg.svd(s, compute_uv=False)
    if len(sv) < 4 or sv[3] < sv[0] * SV_MIN_CAL:
        return ("los estados no separan S0..S3: agrega uno circular o eliptico, o lineales "
                "a otros angulos")
    # Cada estado entra con su potencia libre: cualquier T con T s_k paralelo a s_k
    # para todo k se confunde con el instrumento. Con buenos estados solo T = escalar.
    filas = [np.kron(np.eye(4) - np.outer(v, v) / (v @ v), v) for v in s]
    sv = np.linalg.svd(np.vstack(filas), compute_uv=False)
    if sv[-2] < sv[0] * SV_MIN_CAL:
        return ("con estos estados la potencia de cada uno no se separa de la respuesta "
                "del instrumento: agrega otro estado (L si tenes R, o uno eliptico)")
    return ""


def ajustar_instrumento(intensidades, estados, iteraciones: int = 2000
                        ) -> tuple[np.ndarray, np.ndarray, float]:
    """(W, potencias, residuo) a partir de K estados conocidos y sus series.

    intensidades es K x M (una serie de M fotos por estado) y estados K x 4,
    normalizados. Minimiza sum_k |I_k - a_k W s_k|^2 alternando W y a; la escala
    queda fijada con la potencia media igual a 1. El residuo es la raiz del error
    cuadratico medio relativa a la intensidad media.
    """
    i = np.atleast_2d(np.asarray(intensidades, dtype=np.float64))
    s = np.atleast_2d(np.asarray(estados, dtype=np.float64))
    if len(i) != len(s):
        raise ValueError("hace falta una serie por estado")
    problema = problema_de_estados(s)
    if problema:
        raise ValueError(problema)
    # Arranque exacto: b_k I_k = W s_k es lineal y homogeneo en (W, b), y su
    # solucion es el vector singular mas chico. Sin datos con ruido ya es el
    # optimo; los minimos cuadrados alternados solo lo pulen.
    k, m = i.shape
    escala = float(np.mean(np.abs(i))) or 1.0
    sistema = np.zeros((k * m, 4 * m + k))
    for j in range(k):
        filas = slice(j * m, (j + 1) * m)
        sistema[filas, :4 * m] = np.kron(np.eye(m), s[j])
        sistema[filas, 4 * m + j] = -i[j] / escala
    b = np.linalg.svd(sistema, full_matrices=False)[2][-1][4 * m:]
    b = b if b.sum() > 0 else -b
    a = 1.0 / np.where(np.abs(b) < 1e-12, 1e-12, b)
    a /= a.mean()
    anterior = np.inf
    for _ in range(iteraciones):
        w = (np.linalg.pinv(a[:, None] * s) @ i).T
        p = s @ w.T
        a = np.einsum("km,km->k", i, p) / np.einsum("km,km->k", p, p)
        costo = float(np.sum((i - a[:, None] * p) ** 2))
        a /= a.mean()
        if anterior - costo <= 1e-14 * max(anterior, 1e-300):
            break
        anterior = costo
    w = (np.linalg.pinv(a[:, None] * s) @ i).T
    resto = i - a[:, None] * (s @ w.T)
    return w, a, float(np.sqrt(np.mean(resto ** 2)) / np.mean(np.abs(i)))


def _filas_modelo(theta, retardo, polarizador) -> np.ndarray:
    """Filas polarizador(p) @ retardador(theta, delta), con broadcasting: (..., 4)."""
    th, d, p = (np.deg2rad(np.asarray(v, dtype=np.float64)) for v in (theta, retardo, polarizador))
    c, s = np.cos(2 * th), np.sin(2 * th)
    cd, sd = np.cos(d), np.sin(d)
    cp, sp = np.cos(2 * p), np.sin(2 * p)
    uno = np.ones(np.broadcast(c, cd, cp).shape)
    return 0.5 * np.stack([uno,
                           cp * (c * c + cd * s * s) + sp * (1 - cd) * c * s,
                           cp * (1 - cd) * c * s + sp * (s * s + cd * c * c),
                           sd * (sp * c - cp * s)], axis=-1)


def parametros_de_lamina(w, angulos_deg) -> dict[str, float]:
    """Retardo real y desfases de los ejes que mejor explican una W del dinamico.

    Ajusta el modelo de elementos ideales con tres libertades: el retardo de la
    lamina, el desfase de su eje rapido respecto de la escala (el angulo real es
    el leido mas el desfase) y el angulo real del polarizador fijo. Busqueda en
    grilla de grueso a fino: sin dependencias y sin caer en minimos locales.
    desfase_lamina cerca de +-90 quiere decir que el eje marcado es el lento.
    """
    w = np.asarray(w, dtype=np.float64)
    th = np.asarray(angulos_deg, dtype=np.float64)[:, None]

    def evaluar(d, t, p):
        f = _filas_modelo(th + t[None, :], d[None, :], p[None, :])     # M x G x 4
        g = np.einsum("mgc,mc->g", f, w) / np.einsum("mgc,mgc->g", f, f)
        costo = np.sum((w[:, None, :] - g[None, :, None] * f) ** 2, axis=(0, 2))
        k = int(np.argmin(costo))
        return float(costo[k]), d[k], t[k], p[k], g[k]

    mejor = None
    gruesa = np.arange(-87.5, 90.0, 5.0)
    tt, pp = (v.ravel() for v in np.meshgrid(gruesa, gruesa))
    for d in np.arange(2.5, 180.0, 5.0):
        r = evaluar(np.full(tt.size, d), tt, pp)
        if mejor is None or r[0] < mejor[0]:
            mejor = r
    for paso in (1.0, 0.2, 0.04, 0.008, 0.0016):
        _c, d0, t0, p0, _g = mejor
        rejilla = np.arange(-5, 6) * paso
        dd, tt, pp = (v.ravel() for v in np.meshgrid(np.clip(d0 + rejilla, 0, 180),
                                                    t0 + rejilla, p0 + rejilla))
        mejor = evaluar(dd, tt, pp)
    costo, d, t, p, g = mejor
    envolver = lambda x: (x + 90.0) % 180.0 - 90.0      # noqa: E731 - ejes valen mod 180
    return {"retardo": float(d), "desfase_lamina": float(envolver(t)),
            "desfase_polarizador": float(envolver(p)), "ganancia": float(g),
            "residuo_modelo": float(np.sqrt(costo / w.size) / np.sqrt(np.mean(w ** 2)))}


def error_en_esfera(medido, referencia) -> float:
    """Angulo en grados entre dos estados sobre la esfera de Poincare."""
    u, v = (np.asarray(x, dtype=np.float64)[1:4] for x in (medido, referencia))
    nu, nv = np.linalg.norm(u), np.linalg.norm(v)
    if nu < 1e-12 or nv < 1e-12:
        return float("nan")
    return float(np.degrees(np.arccos(np.clip(u @ v / (nu * nv), -1.0, 1.0))))


def _lectura(stokes) -> tuple[float, float, float]:
    p = parametros(np.asarray(stokes, dtype=np.float64))
    return float(p["azimut"]), float(p["elipticidad"]), float(p["DOP"])


def informe_calibracion(intensidades, estados, w, w_nominal) -> list[dict]:
    """Por estado: la referencia, la camara sin y con calibracion, y la validacion cruzada.

    El error calibrado usa la misma serie con la que se ajusto W, asi que es
    optimista; la validacion cruzada mide cada estado con una W ajustada sin el,
    que es lo que se puede esperar de un estado nuevo.
    """
    i = np.atleast_2d(np.asarray(intensidades, dtype=np.float64))
    s = np.atleast_2d(np.asarray(estados, dtype=np.float64))
    filas = []
    for k in range(len(s)):
        nominal = np.linalg.pinv(w_nominal) @ i[k]
        calibrado = np.linalg.pinv(w) @ i[k]
        resto = [j for j in range(len(s)) if j != k]
        cruzado = float("nan")
        if not problema_de_estados(s[resto]):
            wk = ajustar_instrumento(i[resto], s[resto])[0]
            cruzado = error_en_esfera(np.linalg.pinv(wk) @ i[k], s[k])
        filas.append({"referencia": _lectura(s[k]), "nominal": _lectura(nominal),
                      "calibrado": _lectura(calibrado),
                      "error_nominal": error_en_esfera(nominal, s[k]),
                      "error_calibrado": error_en_esfera(calibrado, s[k]),
                      "error_cruzado": cruzado})
    return filas


def crear_calibracion(metodo: str, angulos_deg, retardo_deg: float, intensidades, estados,
                      nombres=(), camara: str = "") -> dict:
    """Ajusta W y arma el registro que se guarda y se aplica despues."""
    w, potencias, residuo = ajustar_instrumento(intensidades, estados)
    cal = {"version": 1, "fecha": time.strftime("%Y-%m-%d %H:%M"), "camara": camara,
           "metodo": metodo,
           "angulos": None if angulos_deg is None else [float(t) for t in angulos_deg],
           "retardo_nominal": float(retardo_deg), "matriz": w.tolist(),
           "potencias": potencias.tolist(), "residuo": residuo,
           "estados": np.asarray(estados, dtype=np.float64).tolist(),
           "intensidades": np.asarray(intensidades, dtype=np.float64).tolist(),
           "nombres": list(nombres), "lamina": None}
    if metodo == "dinamico":
        cal["lamina"] = parametros_de_lamina(w, angulos_deg)
    else:
        cal["lamina"] = retardo_de_estatico(w)
    return cal


def quitar_ultimo_estado(ses: dict) -> tuple[float, float, float] | None:
    """Saca el ultimo estado guardado de la sesion de calibracion para repetirlo.

    Devuelve la lectura de referencia que se habia escrito (azimut, elipticidad, DOP),
    para volver a ponerla en los campos y corregir solo lo que estaba mal; None si no
    habia estados. Lo que se calculo con esos estados deja de valer.
    """
    if not ses["estados"]:
        return None
    for clave in ("estados", "intensidades", "nombres"):
        ses[clave].pop()
    ses["calculada"] = False
    lecturas = ses.get("lecturas") or []
    return lecturas.pop() if lecturas else None


def calibracion_aplica(cal: dict | None, metodo: str, angulos_deg=None) -> bool:
    """Una W sirve solo para la misma serie: mismo metodo y mismos angulos."""
    if not cal or cal.get("metodo") != metodo:
        return False
    if metodo == "estatico":
        return True
    a, b = np.asarray(cal.get("angulos") or []), np.asarray(angulos_deg)
    return a.shape == b.shape and bool(np.allclose(a, b, atol=1e-6))


def guardar_calibracion(cal: dict, ruta: Path | None = None) -> Path:
    ruta = ruta or ruta_calibracion()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(cal, indent=1), encoding="utf-8")
    return ruta


def cargar_calibracion(ruta: Path | None = None) -> dict | None:
    """La calibracion guardada, o None si no hay o el archivo no se entiende."""
    ruta = ruta or ruta_calibracion()
    try:
        cal = json.loads(ruta.read_text(encoding="utf-8"))
        w = np.asarray(cal["matriz"], dtype=np.float64)
        if w.ndim != 2 or w.shape[1] != 4 or cal["metodo"] not in ("estatico", "dinamico"):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return cal


def describir_calibracion(cal: dict | None) -> str:
    if not cal:
        return "sin calibracion guardada"
    serie = ("estatico, 4 medidas" if cal["metodo"] == "estatico"
             else f"dinamico, {len(cal['angulos'])} tomas")
    texto = f"calibracion del {cal['fecha']} ({serie}, {len(cal['estados'])} estados)"
    if cal.get("lamina"):
        texto += f"\nretardo real de la lamina {cal['lamina']['retardo']:.1f} grados"
    return texto


def eje_lento(lam: dict, retardo_nominal: float) -> bool:
    """True si la lamina resulto tener el eje rapido donde se esperaba el lento.

    Un nominal mayor que 180 (o negativo) ya declara el eje cambiado: delta y
    360 - delta son la misma lamina con los ejes intercambiados, asi que se
    compara contra el signo de sin(delta) declarado, no contra el cero.
    """
    esperado_lento = np.sin(np.deg2rad(retardo_nominal)) < 0
    if "desfase_lamina" in lam:         # dinamico: el retardo sale en 0..180 y el eje en +-90
        return (abs(lam["desfase_lamina"]) > 45) != bool(esperado_lento)
    return (np.sin(np.deg2rad(lam["retardo"])) < 0) != bool(esperado_lento)


def texto_informe(cal: dict, informe: list[dict]) -> str:
    """El informe de calibracion como texto: se muestra y se exporta igual."""
    w = np.asarray(cal["matriz"], dtype=np.float64)
    lineas = [describir_calibracion(cal)]
    if cal.get("camara"):
        lineas.append(f"camara: {cal['camara']}")
    lineas += ["", f"Matriz del instrumento W: {w.shape[0]} fotos x 4 Stokes "
                   "(escala: potencia media de los estados = 1)",
               f"residuo del ajuste: {cal['residuo'] * 100:.2f} % de la intensidad media"]
    if cal["residuo"] > UMBRAL_RESIDUO:
        lineas.append("  ¡residuo alto! la luz vario entre fotos, algo se movio, o una lectura "
                      "de referencia esta mal escrita")
    lam = cal.get("lamina")
    if lam:
        lineas += ["", "Lamina y polarizador (modelo de elementos ideales ajustado a W):",
                   f"  retardo real de la lamina   {lam['retardo']:7.2f} grados  "
                   f"(nominal {cal['retardo_nominal']:g})"]
        if "desfase_lamina" in lam:
            lineas += [f"  desfase del eje rapido      {lam['desfase_lamina']:+7.2f} grados  "
                       "(angulo real = leido + desfase)",
                       f"  angulo real del polarizador {lam['desfase_polarizador']:+7.2f} grados"]
        lineas.append(f"  el modelo deja un residuo de {lam['residuo_modelo'] * 100:.1f} % de W")
        if eje_lento(lam, cal["retardo_nominal"]):
            lineas.append("  ¡el eje marcado como rapido parece ser el lento!")
        if lam["residuo_modelo"] > UMBRAL_RESIDUO:
            lineas.append("  el modelo ideal no explica bien W (elementos imperfectos o algo se "
                          "movio); la W medida corrige igual")
        zona = problema_de_retardo(lam["retardo"], cal["metodo"]) or aviso_de_retardo(
            lam["retardo"], cal["metodo"])
        if zona:
            lineas.append(f"  AVISO sobre el retardo real: {zona}")
    lineas += ["", "Error en la esfera de Poincare (grados), estados en ejes de la camara:",
               f"{'estado':10s}{'referencia az/elip/DOP':>26s}{'sin calibrar':>26s}{'err':>7s}"
               f"{'calibrado':>26s}{'err':>7s}{'cruzada':>9s}"]
    nombres = cal.get("nombres") or []
    fmt = lambda t: f"{t[0]:7.1f}{t[1]:+8.1f}{t[2]:9.3f}  "      # noqa: E731
    for k, f in enumerate(informe):
        nombre = nombres[k] if k < len(nombres) else str(k + 1)
        cruz = f["error_cruzado"]
        lineas.append(f"{nombre:10s}{fmt(f['referencia']):>26s}{fmt(f['nominal']):>26s}"
                      f"{f['error_nominal']:7.2f}{fmt(f['calibrado']):>26s}"
                      f"{f['error_calibrado']:7.2f}"
                      + (f"{cruz:9.2f}" if np.isfinite(cruz) else f"{'-':>9s}"))
    medio = lambda c: np.nanmean([f[c] for f in informe])          # noqa: E731
    cruzados = [f["error_cruzado"] for f in informe if np.isfinite(f["error_cruzado"])]
    lineas += [] if not informe else ["", f"error medio sin calibrar {medio('error_nominal'):.2f}   "
                   f"calibrado {medio('error_calibrado'):.2f}   "
                   + (f"validacion cruzada {np.mean(cruzados):.2f}" if cruzados
                      else "validacion cruzada: hacen falta 7 estados o mas"),
               "El error calibrado sale de los mismos datos del ajuste y es optimista; la "
               "validacion cruzada mide cada",
               "estado con una W ajustada sin el, que es lo esperable para un estado nuevo."]
    if w.shape[0] <= 36:
        lineas += ["", "W (una fila por foto):"]
        lineas += [f"  {n + 1:3d}  " + "  ".join(f"{v:+10.4f}" for v in fila)
                   for n, fila in enumerate(w)]
    return "\n".join(lineas) + "\n"


MONTAJES = ("estatico", "dinamico", "calibracion-estatico", "calibracion-dinamico")


def elementos_esquema(montaje: str) -> dict:
    """Que va en el esquema de cada montaje, sin dibujar nada.

    Devuelve los elementos en el orden del haz (nombre, detalle, tipo), las llaves
    (desde, hasta, texto) que agrupan bloques, el indice del plano donde entra el
    polarimetro de referencia (o None), la lamina que gira (o None) y una nota al
    pie. El orden lamina -> polarizador es el de Goldstein y el de toda la interfaz.
    """
    if montaje not in MONTAJES:
        raise ValueError(f"montaje desconocido: {montaje}")
    dinamico = montaje.endswith("dinamico")
    lamina = (("QWP", "gira entre tomas\ntheta_k = inicio + k*paso", "qwp") if dinamico
              else ("QWP", "fuera en 1, 2, 3\neje rapido a 0 en 4", "qwp"))
    polarizador = (("P", "polarizador\nfijo a 0", "pol") if dinamico
                   else ("ANALIZADOR", "0 / 45 / 90 en 1-3\n45 en 4", "pol"))
    camara = ("CAMARA", "sensor", "caja")
    if montaje.startswith("calibracion"):
        return {"elementos": (("LASER", "He-Ne\n632.8 nm", "caja"),
                              ("ATEN.", "ND o\npolarizador", "pol"),
                              ("P_gen", "polarizador\ngenerador", "pol"),
                              ("QWP_gen", "opcional\nR, L, eliptico", "qwp"),
                              ("REF", "plano de\nreferencia", "ref"),
                              lamina, polarizador, camara),
                "llaves": ((1, 3, "GENERADOR DE ESTADOS"),
                           (5, 7, "POLARIMETRO DE IMAGEN (se calibra)")),
                "referencia": 4,
                "gira": 5 if dinamico else None,
                "nota": "el polarimetro de referencia se pone en REF, se lee y se retira "
                        "antes de cada serie de la camara"}
    return {"elementos": (("FUENTE", "luz a medir\n(o muestra)", "caja"), lamina, polarizador,
                          camara),
            "llaves": ((1, 3, "POLARIMETRO DE IMAGEN"),),
            "referencia": None,
            "gira": 1 if dinamico else None,
            "nota": ("la lamina gira entre tomas; el polarizador queda fijo a 0" if dinamico
                     else "orden del haz: luz -> cuarto de onda -> analizador -> camara "
                          "(al reves, S3 no se puede medir)")}


def dibujar_esquema(c, montaje: str = "calibracion-dinamico") -> None:
    """Dibuja el montaje en un tk.Canvas, escalado a su tamaño."""
    c.delete("all")
    w, h = c.winfo_width(), c.winfo_height()
    if w < 300 or h < 160:
        return
    esq = elementos_esquema(montaje)
    elementos = esq["elementos"]
    margen = 14
    paso = (w - 2 * margen) / len(elementos)
    caja = min(paso * 0.36, 60.0)
    y = h * 0.42
    xs = [margen + paso * (i + 0.5) for i in range(len(elementos))]
    fuente, chica = ("Consolas", 8, "bold"), ("Consolas", 7)
    c.create_line(xs[0], y, xs[-1], y, fill="#ff3030", width=3)        # el haz
    alto = min(70.0, h * 0.30)
    for x, (nombre, sub, tipo) in zip(xs, elementos):
        if tipo == "caja":
            c.create_rectangle(x - caja, y - 22, x + caja, y + 22,
                               fill=CYBER["panel"], outline=CYBER["texto"], width=2)
            c.create_text(x, y, text=nombre, fill=CYBER["texto"], font=fuente)
        elif tipo == "pol":
            c.create_rectangle(x - 3, y - alto / 2, x + 3, y + alto / 2,
                               fill=CYBER["neon"], outline="")
            c.create_text(x, y - alto / 2 - 9, text=nombre, fill=CYBER["neon"], font=fuente)
        elif tipo == "qwp":
            c.create_rectangle(x - 6, y - alto / 2, x + 6, y + alto / 2,
                               fill=CYBER["neon2"], outline="")
            c.create_text(x, y - alto / 2 - 9, text=nombre, fill=CYBER["neon2"], font=fuente)
        else:
            c.create_line(x, y - alto / 2, x, y + alto / 2, fill=CYBER["ok"], dash=(4, 3),
                          width=2)
            c.create_text(x, y - alto / 2 - 9, text="REF", fill=CYBER["ok"], font=fuente)
        if tipo != "ref":
            c.create_text(x, y + alto / 2 + 16, text=sub, fill=CYBER["tenue"], font=chica,
                          justify="center")
    if esq["gira"] is not None:            # flecha de giro junto a la lamina que rota
        x = xs[esq["gira"]]
        c.create_arc(x + 12, y - 14, x + 40, y + 14, start=110, extent=280, style="arc",
                     outline=CYBER["neon2"], width=2)
        c.create_text(x + 44, y - 16, text="gira", anchor="w", fill=CYBER["neon2"], font=chica)
    if esq["referencia"] is not None:
        # El polarimetro de referencia entra y sale del plano de referencia.
        xr = xs[esq["referencia"]]
        yb = h - 44
        c.create_rectangle(xr - paso * 0.75, yb - 16, xr + paso * 0.75, yb + 16,
                           fill=CYBER["panel"], outline=CYBER["ok"], width=2)
        c.create_text(xr, yb, text="POLARIMETRO DE\nREFERENCIA", fill=CYBER["ok"], font=chica,
                      justify="center")
        c.create_line(xr, yb - 16, xr, y + alto / 2 + 2, fill=CYBER["ok"], dash=(2, 3),
                      arrow="both")
        c.create_text(xr + paso * 0.8, yb - 2, anchor="w", fill=CYBER["tenue"], font=chica,
                      text="montura abatible:\nse pone, se lee,\nse retira")
    for a, b, texto in esq["llaves"]:
        color = CYBER["neon"] if "POLARIMETRO" in texto else CYBER["texto"]
        x0, x1 = xs[a] - paso * 0.4, xs[b] + paso * 0.4
        yl = 14
        c.create_line(x0, yl + 8, x0, yl, x1, yl, x1, yl + 8, fill=color)
        c.create_text((x0 + x1) / 2, yl - 1, text=texto, fill=color, font=chica, anchor="s")
    c.create_text(w / 2, h - 10, text=esq["nota"], fill=CYBER["tenue"], font=chica)


# --- interfaz grafica -------------------------------------------------------

class PolarimetroGUI:
    """Ventana del polarimetro: metodos, guia paso a paso e imagen en vivo.

    Arranca en el menu de metodos; el estatico abre el visor con el panel de
    instrucciones, y cada medida tomada recalcula la imagen de polarizacion con
    lo que haya hasta el momento.
    """

    INTERVALO_MS = 40

    def __init__(self, root, cfg: Config) -> None:
        import threading
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk, self.threading = tk, ttk, threading
        self.root, self.cfg = root, cfg
        self.cam: Camera | None = None
        self.dark = load_dark(cfg.dark_path)
        self.frame: np.ndarray | None = None
        self.lock = threading.Lock()
        self.hilo: threading.Thread | None = None
        self.corriendo = threading.Event()
        self.realce_on = True
        self.cola = ColaAjustes()
        self.win_ajustes = None
        self.medidas: dict[int, np.ndarray] = {}
        self.paso_actual = 0
        # Metodo en curso: el estatico tiene sus cuatro pasos fijos; el dinamico,
        # uno por angulo de la lamina.
        self.metodo = "estatico"
        self.pasos: tuple[Paso, ...] = PASOS_ESTATICO
        self.angulos: np.ndarray | None = None
        self.retardo = RETARDO_QWP
        self.params: dict[str, np.ndarray] | None = None
        self.photo = self.photo_pol = None
        self._img_id = self._pol_id = None
        self._tick_id = None        # para cancelar el redibujo al cambiar de pantalla
        self._disp: dict[str, tuple] = {}     # rectangulo dibujado de cada canvas
        self.modo_estados = False
        self.modo_elipse = False
        # Esfera de Poincare: ventana aparte, con su propia vista y su cache por version.
        self.win_esfera = None
        self.modo_esfera = "promedio"
        self.vista_esfera = list(VISTA_ESFERA)
        self.zoom_esfera = 1.0
        self.pan_esfera = [0.0, 0.0]
        self.auto_giro = False
        self._auto_giro_id = None
        self._cache_esfera: dict = {}
        self._esfera_clave = None
        self.pixel_sel: tuple[int, int] | None = None
        # Los mapas se recalculan solo cuando entra una medida, no en cada
        # cuadro: sobre 1280x1024 son varios ms que no hay por que gastar.
        self._version = 0
        self._ultimo_frame: np.ndarray | None = None   # el que se dibujo por ultima vez
        self._ultima_vista: tuple | None = None
        self._cache = {}
        # Calibracion: la guardada se aplica a las medidas que hagan la misma serie;
        # sesion_cal junta los estados de referencia mientras se calibra.
        self.calibracion = cargar_calibracion()
        self.usar_cal = True
        self.calibrando = False
        self.sesion_cal: dict | None = None
        self.var_metodo_cal = None
        self._widgets_dinamicos = []

        root.title("Polarimetro - camara de polarizacion")
        ancho = min(1200, root.winfo_screenwidth() - 60)
        alto = min(780, root.winfo_screenheight() - 90)
        root.geometry(f"{ancho}x{alto}")
        root.minsize(900, 560)
        root.protocol("WM_DELETE_WINDOW", self.cerrar)

        self.contenedor = ttk.Frame(root)
        self.contenedor.pack(fill="both", expand=True)
        self._pantalla_metodos()

    # --- pantalla 1: eleccion de metodo ---

    def _limpiar(self) -> None:
        # Cancelar antes de destruir: si queda un after pendiente, se despierta
        # apuntando a widgets muertos y tira "bad window path name".
        self._parar_tick()
        self._cerrar_esfera()
        self._config_estatica = False       # solo la pantalla del estatico lo vuelve a poner
        for w in self.contenedor.winfo_children():
            w.destroy()

    def _parar_tick(self) -> None:
        if self._tick_id is not None:
            self.root.after_cancel(self._tick_id)
            self._tick_id = None

    def _pantalla_metodos(self) -> None:
        """Menu de metodos. Es la pantalla de entrada del programa."""
        from tkinter import messagebox
        ses = self.sesion_cal
        if ses and ses["estados"] and not ses.get("calculada") and not messagebox.askyesno(
                "Calibracion sin terminar",
                f"Hay {len(self.sesion_cal['estados'])} estados de referencia guardados "
                "y la calibracion no se calculo.\n¿Descartarlos y volver al menu?"):
            return
        self.calibrando, self.sesion_cal = False, None
        self.detener()
        self._limpiar()
        ttk = self.ttk
        caja = ttk.Frame(self.contenedor, padding=30)
        caja.place(relx=0.5, rely=0.5, anchor="center")

        ttk.Label(caja, text="CAMARA DE POLARIZACION", font=("Consolas", 18, "bold"),
                  foreground=CYBER["neon"]).pack()
        ttk.Label(caja, text="elegi el metodo de medida de los parametros de Stokes",
                  foreground=CYBER["tenue"], font=("Consolas", 9)).pack(pady=(4, 20))

        ttk.Button(caja, text="Metodo estatico\npolarizador lineal y lamina cuarto de onda",
                   style="Neon.TButton", command=self._metodo_estatico).pack(
            fill="x", ipady=8)
        ttk.Label(caja, text="cuatro medidas, Goldstein cap. 6", foreground=CYBER["tenue"],
                  font=("Consolas", 8)).pack(pady=(2, 14))

        ttk.Button(caja, text="Metodo dinamico\ncuarto de onda rotante y polarizador lineal",
                   command=self._pantalla_config_dinamico).pack(fill="x", ipady=8)
        ttk.Label(caja, text="analisis de Fourier de la señal modulada",
                  foreground=CYBER["tenue"], font=("Consolas", 8)).pack(pady=(2, 14))

        ttk.Button(caja, text="Calibracion con polarimetro\nde referencia (laser 632.8 nm)",
                   command=self._pantalla_config_calibracion).pack(fill="x", ipady=8)
        ttk.Label(caja, text="matriz del instrumento medida con estados conocidos",
                  foreground=CYBER["tenue"], font=("Consolas", 8)).pack(pady=(2, 0))
        ttk.Label(caja, text=describir_calibracion(self.calibracion), justify="center",
                  foreground=CYBER["ok"] if self.calibracion else CYBER["tenue"],
                  font=("Consolas", 8)).pack(pady=(14, 0))

    def _leer_retardo(self) -> tuple[float, str]:
        """(retardo, problema): el campo de retardo tal como lo escribio el usuario."""
        try:
            retardo = float(self.var_retardo.get().replace(",", "."))
        except ValueError:
            return RETARDO_QWP, "escribi el retardo de la lamina como un numero"
        return retardo, problema_de_retardo(retardo, self.metodo_del_retardo())

    def metodo_del_retardo(self) -> str:
        """El metodo al que se le revisa el retardo: el de la pantalla de configuracion."""
        return "estatico" if getattr(self, "_config_estatica", False) or \
            self._calibrando_estatico() else "dinamico"

    def _texto_retardo(self, retardo: float, problema: str) -> tuple[str, bool]:
        """(texto, hay_alerta) para la linea de retardo de las pantallas de configuracion."""
        if problema:
            return problema, True
        aviso = aviso_de_retardo(retardo, self.metodo_del_retardo())
        if aviso:
            return aviso, True
        rangos = " o ".join(f"{a:.0f} a {b:.0f}"
                            for a, b in rangos_de_retardo(self.metodo_del_retardo()))
        return f"retardo {retardo:g} grados: sin avisos (el metodo rinde bien de {rangos} grados)", False

    def _confirmar_retardo(self, retardo: float) -> bool:
        """Avisa con una ventana si el retardo es malo; True si el usuario sigue igual."""
        from tkinter import messagebox
        aviso = aviso_de_retardo(retardo, self.metodo_del_retardo())
        return not aviso or messagebox.askyesno(
            "Retardo fuera del rango recomendado",
            aviso + "\n\n¿Continuar de todos modos?", icon="warning")

    def _metodo_estatico(self) -> None:
        self._pantalla_config_estatico()

    def _pantalla_config_estatico(self) -> None:
        """El retardo de la lamina del metodo estatico (90 = cuarto de onda exacto)."""
        tk, ttk = self.tk, self.ttk
        self.detener()
        self._limpiar()
        self.var_metodo_cal = None
        self._config_estatica = True
        caja = ttk.Frame(self.contenedor, padding=30)
        caja.place(relx=0.5, rely=0.5, anchor="center")
        ttk.Label(caja, text="METODO ESTATICO", font=("Consolas", 16, "bold"),
                  foreground=CYBER["neon"]).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(caja, text="cuatro medidas: tres sin lamina y una con la lamina puesta\n"
                             "orden del haz: luz -> cuarto de onda -> analizador -> camara",
                  foreground=CYBER["tenue"], font=("Consolas", 9), justify="left"
                  ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 16))
        self.var_retardo = tk.StringVar(value=f"{RETARDO_QWP:g}")
        ttk.Label(caja, text="Retardo de la lamina (grados)").grid(row=2, column=0, sticky="w",
                                                                  pady=3)
        ttk.Entry(caja, width=10, textvariable=self.var_retardo).grid(
            row=2, column=1, sticky="w", padx=(12, 0), pady=3)
        ttk.Label(caja, text="90 = cuarto de onda exacto. Otro valor sirve si lo conoces: S3 sale "
                             "de\nS3 = (2 I4 - S0 - S2 cos d) / sin d. No sirve con d = 0, 180 o 360.",
                  foreground=CYBER["tenue"], font=("Consolas", 8), justify="left"
                  ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self.lbl_config = ttk.Label(caja, text="", font=("Consolas", 9), justify="left",
                                    wraplength=440)
        self.lbl_config.grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))
        lienzo = tk.Canvas(caja, width=660, height=210, background=CYBER["hundido"],
                           highlightthickness=1, highlightbackground=CYBER["borde"])
        lienzo.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        lienzo.bind("<Configure>", lambda _e: dibujar_esquema(lienzo, "estatico"))
        fila = ttk.Frame(caja)
        fila.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Button(fila, text="< volver", command=self._pantalla_metodos).pack(side="left")
        self.btn_comenzar = ttk.Button(fila, text="Comenzar las 4 medidas", style="Neon.TButton",
                                       command=self._comenzar_estatico)
        self.btn_comenzar.pack(side="right")
        self.var_retardo.trace_add("write", lambda *_a: self._revisar_retardo_estatico())
        self._revisar_retardo_estatico()

    def _revisar_retardo_estatico(self) -> None:
        retardo, problema = self._leer_retardo()
        if problema and "numero" in problema:
            texto, alerta = problema, True
        else:
            texto, alerta = self._texto_retardo(retardo, problema)
        self.lbl_config.config(text=texto, foreground=CYBER["alerta" if alerta else "texto"])
        self.btn_comenzar.config(state="disabled" if problema else "normal")

    def _comenzar_estatico(self) -> None:
        retardo, problema = self._leer_retardo()
        if problema or not self._confirmar_retardo(retardo):
            return
        self._config_estatica = False
        self.metodo, self.angulos, self.retardo = "estatico", None, retardo
        self.pasos = pasos_estaticos(retardo)
        self._pantalla_medida()

    # --- pantalla 2b: configuracion del metodo dinamico ---

    def _campos_dinamicos(self, caja, fila: int) -> int:
        """Los campos de la serie dinamica, en caja desde la fila dada. Devuelve la siguiente.

        Los comparten la medida dinamica y la calibracion, que tiene que hacer
        exactamente la misma serie que despues va a corregir.
        """
        tk, ttk = self.tk, self.ttk
        self.var_tomas = tk.StringVar(value="16")
        self.var_inicio = tk.StringVar(value="0")
        self.var_recorrido = tk.StringVar(value="360")
        self.var_retardo = tk.StringVar(value=f"{RETARDO_QWP:g}")
        self._widgets_dinamicos = []
        filas = (("Numero de tomas", ttk.Spinbox(caja, from_=4, to=360, width=8,
                                                 textvariable=self.var_tomas)),
                 ("Angulo inicial de la lamina (grados)",
                  ttk.Entry(caja, width=10, textvariable=self.var_inicio)),
                 ("Recorrido total (grados)",
                  ttk.Combobox(caja, width=8, state="readonly", textvariable=self.var_recorrido,
                               values=[f"{r:g}" for r in RECORRIDOS])),
                 ("Retardo de la lamina (grados, 90 = cuarto de onda)",
                  ttk.Entry(caja, width=10, textvariable=self.var_retardo)))
        for i, (texto, w) in enumerate(filas, start=fila):
            ttk.Label(caja, text=texto).grid(row=i, column=0, sticky="w", pady=3)
            w.grid(row=i, column=1, sticky="w", padx=(12, 0), pady=3)
            self._widgets_dinamicos.append(w)
        self.lbl_config = ttk.Label(caja, text="", font=("Consolas", 9), justify="left",
                                    wraplength=440)
        self.lbl_config.grid(row=fila + 4, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.lbl_retardo = ttk.Label(caja, text="", font=("Consolas", 9), justify="left",
                                     wraplength=440)
        self.lbl_retardo.grid(row=fila + 5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        for v in (self.var_tomas, self.var_inicio, self.var_recorrido, self.var_retardo):
            v.trace_add("write", lambda *_a: self._revisar_config())
        return fila + 6

    def _pantalla_config_dinamico(self) -> None:
        """Cuantas tomas, desde que angulo y cuanto gira la lamina."""
        ttk = self.ttk
        self.detener()
        self._limpiar()
        self.var_metodo_cal = None
        caja = ttk.Frame(self.contenedor, padding=30)
        caja.place(relx=0.5, rely=0.5, anchor="center")
        ttk.Label(caja, text="METODO DINAMICO", font=("Consolas", 16, "bold"),
                  foreground=CYBER["neon"]).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(caja, text="cuarto de onda rotante y polarizador lineal fijo a 0 grados\n"
                             "orden del haz: luz -> cuarto de onda -> polarizador -> camara",
                  foreground=CYBER["tenue"], font=("Consolas", 9), justify="left"
                  ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 16))
        sig = self._campos_dinamicos(caja, 2)
        lienzo = self.tk.Canvas(caja, width=660, height=210, background=CYBER["hundido"],
                                highlightthickness=1, highlightbackground=CYBER["borde"])
        lienzo.grid(row=sig, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        lienzo.bind("<Configure>", lambda _e: dibujar_esquema(lienzo, "dinamico"))
        sig += 1
        fila = ttk.Frame(caja)
        fila.grid(row=sig, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Button(fila, text="< volver", command=self._pantalla_metodos).pack(side="left")
        self.btn_comenzar = ttk.Button(fila, text="Comenzar la serie", style="Neon.TButton",
                                       command=self._comenzar_dinamico)
        self.btn_comenzar.pack(side="right")
        self._revisar_config()

    def _leer_config(self) -> tuple[np.ndarray, float, str]:
        """(angulos, retardo, problema). El problema es vacio si la serie sirve."""
        try:
            n = int(self.var_tomas.get())
            inicio = float(self.var_inicio.get().replace(",", "."))
            recorrido = float(self.var_recorrido.get())
            retardo = float(self.var_retardo.get().replace(",", "."))
        except ValueError:
            return np.array([]), RETARDO_QWP, "escribi numeros en todos los campos"
        if not 4 <= n <= 360:
            return np.array([]), retardo, "el numero de tomas va de 4 a 360"
        if problema_de_retardo(retardo, "dinamico"):
            return np.array([]), retardo, problema_de_retardo(retardo, "dinamico")
        angulos = angulos_dinamicos(n, inicio, recorrido)
        problema = problema_de_tomas(angulos, retardo)
        if problema:
            problema += (f". Con {recorrido:g} grados proba con "
                         f"{tomas_validas_cercanas(n, recorrido, inicio, retardo)} tomas.")
        return angulos, retardo, problema

    def _calibrando_estatico(self) -> bool:
        var = getattr(self, "var_metodo_cal", None)
        return var is not None and var.get().startswith("estatico")

    def _revisar_config(self) -> None:
        if self._calibrando_estatico():
            # Solo el retardo nominal cuenta en el estatico (para la comparacion sin calibrar).
            for w in self._widgets_dinamicos[:3]:
                w.state(["disabled"])
            self._widgets_dinamicos[3].state(["!disabled"])
            retardo, problema = self._leer_retardo()
            texto, alerta = self._texto_retardo(retardo, problema)
            self.lbl_config.config(text="4 medidas por estado de referencia, las del metodo "
                                        "estatico", foreground=CYBER["texto"])
            self.lbl_retardo.config(text=texto, foreground=CYBER["alerta" if alerta else "tenue"])
            self.btn_comenzar.config(state="disabled" if problema else "normal")
            return
        for w in self._widgets_dinamicos:
            w.state(["!disabled"])
        angulos, retardo, problema = self._leer_config()
        _txt, alerta = self._texto_retardo(retardo, problema_de_retardo(retardo, "dinamico"))
        self.lbl_retardo.config(
            text=_txt, foreground=CYBER["alerta" if alerta else "tenue"])
        if problema:
            self.lbl_config.config(text=problema, foreground=CYBER["alerta"])
            self.btn_comenzar.config(state="disabled")
            return
        paso = float(self.var_recorrido.get()) / len(angulos)
        lista = ", ".join(f"{t:g}" for t in np.round(angulos[:12], 2))
        if len(angulos) > 12:
            lista += f", ... ({len(angulos) - 12} mas)"
        self.lbl_config.config(
            text=f"{len(angulos)} tomas, paso de {paso:g} grados\n"
                 f"angulos de la lamina: {lista}\n"
                 "(al pasar de 360 se vuelve a contar desde 0)",
            foreground=CYBER["texto"])
        self.btn_comenzar.config(state="normal")

    def _comenzar_dinamico(self) -> None:
        angulos, retardo, problema = self._leer_config()
        if problema or not self._confirmar_retardo(retardo):
            return
        self.metodo, self.angulos, self.retardo = "dinamico", angulos, retardo
        self.pasos = pasos_dinamicos(angulos)
        self._pantalla_medida()

    # --- pantalla 2c: calibracion con polarimetro de referencia ---

    def _pantalla_config_calibracion(self) -> None:
        """Esquema del montaje, los pasos en orden y la serie que se va a calibrar."""
        tk, ttk = self.tk, self.ttk
        self.detener()
        self._limpiar()
        self.calibrando, self.sesion_cal = False, None

        izq = ttk.Frame(self.contenedor, padding=(16, 12, 8, 12))
        izq.pack(side="left", fill="y")
        ttk.Label(izq, text="CALIBRACION", font=("Consolas", 16, "bold"),
                  foreground=CYBER["neon"]).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(izq, text="con polarimetro de punto de referencia\n"
                            "la camara mide la misma serie que va a corregir",
                  foreground=CYBER["tenue"], font=("Consolas", 9), justify="left"
                  ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 12))

        ttk.Label(izq, text="Serie a calibrar").grid(row=2, column=0, sticky="w", pady=3)
        self.var_metodo_cal = tk.StringVar(value="dinamico (lamina rotante)")
        combo = ttk.Combobox(izq, width=24, state="readonly", textvariable=self.var_metodo_cal,
                             values=["dinamico (lamina rotante)", "estatico (4 medidas)"])
        combo.grid(row=2, column=1, sticky="w", padx=(12, 0), pady=3)
        sig = self._campos_dinamicos(izq, 3)
        self.var_metodo_cal.trace_add("write", lambda *_a: (self._revisar_config(),
                                                            self._redibujar_esquema()))

        ttk.Label(izq, text="Polarimetro de referencia", font=("Consolas", 9, "bold"),
                  foreground=CYBER["neon2"]).grid(row=sig, column=0, columnspan=2,
                                                  sticky="w", pady=(14, 2))
        self.var_desfase = tk.StringVar(value="0")
        ttk.Label(izq, text="Desfase de azimut (grados)").grid(row=sig + 1, column=0,
                                                              sticky="w", pady=3)
        ttk.Entry(izq, width=10, textvariable=self.var_desfase).grid(
            row=sig + 1, column=1, sticky="w", padx=(12, 0), pady=3)
        self.var_invertir = tk.BooleanVar(value=False)
        ttk.Checkbutton(izq, text="invertir S3 (convencion de giro contraria)",
                        variable=self.var_invertir).grid(row=sig + 2, column=0, columnspan=2,
                                                         sticky="w", pady=3)
        ttk.Label(izq, text="se restan/corrigen en cada lectura (paso 3)",
                  foreground=CYBER["tenue"], font=("Consolas", 8)
                  ).grid(row=sig + 3, column=0, columnspan=2, sticky="w")

        fila = ttk.Frame(izq)
        fila.grid(row=sig + 4, column=0, columnspan=2, sticky="ew", pady=(18, 0))
        ttk.Button(fila, text="< volver", command=self._pantalla_metodos).pack(side="left")
        self.btn_comenzar = ttk.Button(fila, text="Comenzar calibracion", style="Neon.TButton",
                                       command=self._comenzar_calibracion)
        self.btn_comenzar.pack(side="right")
        ttk.Label(izq, text=describir_calibracion(self.calibracion), justify="left",
                  foreground=CYBER["tenue"], font=("Consolas", 8)
                  ).grid(row=sig + 5, column=0, columnspan=2, sticky="w", pady=(12, 0))

        der = ttk.Frame(self.contenedor, padding=(8, 12, 16, 12))
        der.pack(side="right", fill="both", expand=True)
        ttk.Label(der, text="ESQUEMA DEL MONTAJE", font=("Consolas", 9, "bold"),
                  foreground=CYBER["neon2"]).pack(anchor="w")
        self.canvas_esquema = tk.Canvas(der, height=250, background=CYBER["hundido"],
                                        highlightthickness=1, highlightbackground=CYBER["borde"])
        self.canvas_esquema.pack(fill="x", pady=(4, 10))
        self.canvas_esquema.bind("<Configure>", lambda _e: self._redibujar_esquema())
        ttk.Label(der, text="PASOS, EN ORDEN", font=("Consolas", 9, "bold"),
                  foreground=CYBER["neon2"]).pack(anchor="w")
        marco = ttk.Frame(der)
        marco.pack(fill="both", expand=True, pady=(4, 0))
        texto = tk.Text(marco, wrap="word", font=("Consolas", 9), background=CYBER["panel"],
                        foreground=CYBER["texto"], relief="flat", padx=10, pady=8,
                        highlightthickness=0)
        barra = ttk.Scrollbar(marco, orient="vertical", command=texto.yview)
        texto.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        texto.pack(side="left", fill="both", expand=True)
        texto.tag_configure("titulo", foreground=CYBER["neon"], font=("Consolas", 10, "bold"))
        texto.tag_configure("tenue", foreground=CYBER["tenue"])
        for n, (titulo, detalle) in enumerate(PASOS_CALIBRACION, start=1):
            texto.insert("end", f"{n}. {titulo}\n", "titulo")
            texto.insert("end", detalle + "\n\n")
        texto.insert("end", "Estados sugeridos y como armarlos\n", "titulo")
        for nombre, como in ESTADOS_SUGERIDOS:
            texto.insert("end", f"  {nombre:9s}{como}\n")
        texto.insert("end", "\nCon H, V, +45, -45 y R solos hay ambiguedad (los cuatro lineales "
                            "viven en un plano): hace falta L. Con 7 estados el informe trae "
                            "ademas validacion cruzada.\n", "tenue")
        texto.config(state="disabled")
        self._revisar_config()

    def _redibujar_esquema(self) -> None:
        c = getattr(self, "canvas_esquema", None)
        if c is not None and c.winfo_exists():
            dibujar_esquema(c, "calibracion-estatico" if self._calibrando_estatico()
                            else "calibracion-dinamico")

    def _comenzar_calibracion(self) -> None:
        from tkinter import messagebox
        try:
            desfase = float(self.var_desfase.get().replace(",", "."))
        except ValueError:
            messagebox.showerror("Desfase", "El desfase de azimut tiene que ser un numero.")
            return
        if self._calibrando_estatico():
            retardo, problema = self._leer_retardo()
            if problema or not self._confirmar_retardo(retardo):
                return
            self.metodo, self.pasos, self.angulos = "estatico", pasos_estaticos(retardo), None
            self.retardo = retardo
        else:
            angulos, retardo, problema = self._leer_config()
            if problema or not self._confirmar_retardo(retardo):
                return
            self.metodo, self.angulos, self.retardo = "dinamico", angulos, retardo
            self.pasos = pasos_dinamicos(angulos)
        self.calibrando = True
        self.sesion_cal = {"estados": [], "intensidades": [], "nombres": [], "lecturas": [],
                           "desfase": desfase, "invertir": bool(self.var_invertir.get())}
        self._pantalla_medida()

    # --- pantalla 3: guia de medida, para los dos metodos ---

    def _pantalla_medida(self) -> None:
        tk, ttk = self.tk, self.ttk
        self._limpiar()
        self.medidas.clear()
        self.paso_actual = 0
        self.params = None
        self._img_id = self._pol_id = None
        self.pixel_sel = None
        self._cache.clear()
        self._disp.clear()

        columna = ttk.Frame(self.contenedor)
        columna.pack(side="left", fill="y")
        izq = panel_con_scroll(columna, ancho=300)

        ttk.Button(izq, text="< volver a los metodos",
                   command=self._pantalla_metodos).pack(fill="x")
        titulo = (f"METODO DINAMICO  {len(self.pasos)} tomas"
                  if self.metodo == "dinamico" else "METODO ESTATICO  4 medidas")
        if abs(self.retardo - RETARDO_QWP) > 1e-9:
            titulo += f"\nlamina de {self.retardo:g} grados"
        ttk.Label(izq, text=("CALIBRACION - " if self.calibrando else "") + titulo,
                  font=("Consolas", 9, "bold"), foreground=CYBER["neon2"]
                  ).pack(anchor="w", pady=(6, 0))

        f = ttk.LabelFrame(izq, text="Camara", padding=6)
        f.pack(fill="x", pady=(8, 0))
        self.lbl_cam = ttk.Label(f, text="...", font=("Consolas", 9), justify="left",
                                 wraplength=280)
        self.lbl_cam.pack(anchor="w")
        self.lbl_aviso = ttk.Label(f, text="", font=("Consolas", 8), justify="left",
                                   wraplength=280, foreground=CYBER["alerta"])
        self.lbl_aviso.pack(anchor="w")
        ttk.Button(f, text=TEXTO_DETECTAR, command=self.detectar).pack(fill="x", pady=(6, 0))
        ttk.Button(f, text="Instalar drivers",
                   command=lambda: accion_instalar_drivers(self.root)).pack(fill="x", pady=(4, 0))
        ttk.Button(f, text="Ajustes de camara...",
                   command=lambda: abrir_ajustes(self.root, self)).pack(fill="x", pady=(4, 0))
        ttk.Button(f, text="Autoajustar luz",
                   command=lambda: pedir_autoluz(self)).pack(fill="x", pady=(4, 0))
        fila = ttk.Frame(f)
        fila.pack(fill="x", pady=(6, 0))
        self.btn_iniciar = ttk.Button(fila, text="Iniciar visor", style="Neon.TButton",
                                      command=self.iniciar)
        self.btn_iniciar.pack(side="left", fill="x", expand=True)
        self.btn_detener = ttk.Button(fila, text="Detener", command=self.detener)
        self.btn_detener.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.var_realce = tk.BooleanVar(value=self.realce_on)
        self.chk_realce = ttk.Checkbutton(f, text="Realzar en pantalla",
                                          variable=self.var_realce, command=self._cambiar_realce)
        self.chk_realce.pack(anchor="w", pady=(6, 0))

        f = ttk.LabelFrame(izq, text="Montaje para esta medida", padding=6)
        f.pack(fill="x", pady=(8, 0))
        self.lbl_paso = ttk.Label(f, text="", font=("Consolas", 10, "bold"),
                                  foreground=CYBER["neon"], justify="left", wraplength=280)
        self.lbl_paso.pack(anchor="w")
        self.lbl_montaje = ttk.Label(f, text="", font=("Consolas", 9), justify="left",
                                     wraplength=280)
        self.lbl_montaje.pack(anchor="w", pady=(6, 0))
        ttk.Label(f, text="orden del haz:\nluz -> cuarto de onda -> "
                          + ("polarizador fijo" if self.metodo == "dinamico" else "analizador")
                          + " -> camara",
                  font=("Consolas", 8), foreground=CYBER["tenue"], justify="left",
                  wraplength=280
                  ).pack(anchor="w", pady=(8, 0))
        ttk.Button(f, text="Ver esquema del montaje", command=self._ventana_esquema).pack(
            fill="x", pady=(6, 0))

        self.btn_tomar = ttk.Button(izq, text="Tomar fotografia", style="Neon.TButton",
                                    command=self.tomar)
        self.btn_tomar.pack(fill="x", pady=(8, 0))
        self.btn_repetir = ttk.Button(izq, text="Repetir el paso anterior", command=self.repetir)
        self.btn_repetir.pack(fill="x", pady=(4, 0))

        self.var_usar_cal = tk.BooleanVar(value=self.usar_cal)
        if self.calibrando:
            self._panel_calibracion(izq)
        elif calibracion_aplica(self.calibracion, self.metodo, self.angulos):
            f = ttk.LabelFrame(izq, text="Calibracion", padding=6)
            f.pack(fill="x", pady=(8, 0))
            ttk.Checkbutton(f, text="Usar calibracion", variable=self.var_usar_cal,
                            command=self._cambiar_usar_cal).pack(anchor="w")
            ttk.Label(f, text=describir_calibracion(self.calibracion), font=("Consolas", 8),
                      foreground=CYBER["tenue"], justify="left", wraplength=280
                      ).pack(anchor="w", pady=(4, 0))

        f = ttk.LabelFrame(izq, text="Serie", padding=6)
        f.pack(fill="both", pady=(8, 0))
        cols = ("n", "qwp", "analiz", "estado")
        self.tabla = self.ttk.Treeview(f, columns=cols, show="headings",
                                       height=min(len(self.pasos), 8))
        for c, a in zip(cols, (30, 90, 60, 80)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="w")
        self.tabla.pack(fill="both", expand=True)

        self.btn_exportar = None
        f = ttk.LabelFrame(izq, text="Exportar", padding=6)
        if not self.calibrando:
            f.pack(fill="x", pady=(8, 0))
        fila = ttk.Frame(f)
        fila.pack(fill="x")
        ttk.Label(fila, text="fotos en").pack(side="left")
        self.var_formato = tk.StringVar(value=".npy")
        ttk.Combobox(fila, textvariable=self.var_formato, state="readonly", width=8,
                     values=[".npy", ".tiff", ".png", ".jpg"]).pack(side="right")
        self.btn_exportar = ttk.Button(f, text="Exportar datos...", command=self.exportar)
        self.btn_exportar.pack(fill="x", pady=(6, 0))
        ttk.Label(f, text="Stokes siempre en .npz float64:\nson angulos y cocientes, no\n"
                          "sobreviven a 8 bits", font=("Consolas", 8),
                  foreground=CYBER["tenue"], justify="left").pack(anchor="w", pady=(6, 0))
        self.lbl_export = ttk.Label(f, text="", foreground=CYBER["ok"],
                                    font=("Consolas", 8), justify="left", wraplength=280)
        self.lbl_export.pack(anchor="w")

        der = ttk.Frame(self.contenedor, padding=(0, 8, 8, 8))
        der.pack(side="right", fill="both", expand=True)
        self.canvas = tk.Canvas(der, background=CYBER["hundido"], highlightthickness=1,
                                highlightbackground=CYBER["borde"])
        self.canvas.pack(side="left", fill="both", expand=True)

        col = ttk.Frame(der, width=345)
        col.pack(side="right", fill="y", padx=(6, 0))
        col.pack_propagate(False)
        ttk.Label(col, text="IMAGEN DE POLARIZACION", font=("Consolas", 9, "bold"),
                  foreground=CYBER["neon2"]).pack(anchor="w")
        fila = ttk.Frame(col)
        fila.pack(fill="x", pady=(4, 0))
        self.btn_estados = ttk.Button(fila, text="Mapa de estados",
                                      command=self.alternar_estados)
        self.btn_estados.pack(side="left", fill="x", expand=True)
        self.btn_elipse = ttk.Button(fila, text="Elipse por pixel",
                                     command=self.alternar_elipse)
        self.btn_elipse.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.btn_esfera = ttk.Button(col, text="Esfera de Poincare", command=self.abrir_esfera)
        self.btn_esfera.pack(fill="x", pady=(4, 0))

        # Altura minima chica a proposito: expand=True le da todo lo que sobre,
        # pero si pide mucho, los paneles de abajo quedan cortados.
        self.canvas_pol = tk.Canvas(col, background=CYBER["hundido"], highlightthickness=1,
                                    highlightbackground=CYBER["neon2"], height=140)
        self.canvas_pol.pack(fill="both", expand=True, pady=(4, 0))
        self.canvas_pol.bind("<Button-1>", self._on_click_pol)
        self.lbl_pol = ttk.Label(col, text="faltan medidas", font=("Consolas", 8),
                                 foreground=CYBER["tenue"], justify="left", wraplength=325)
        self.lbl_pol.pack(anchor="w", pady=(4, 0))
        self.lbl_modo = ttk.Label(col, font=("Consolas", 8), foreground=CYBER["tenue"],
                                  justify="left", wraplength=325)
        self.lbl_modo.pack(anchor="w", pady=(2, 0))

        self.canvas_elipse = tk.Canvas(col, background=CYBER["hundido"], height=132,
                                       highlightthickness=1,
                                       highlightbackground=CYBER["neon"])
        self.canvas_leyenda = tk.Canvas(col, background=CYBER["fondo"], height=60,
                                        highlightthickness=0)

        if self.cam is None:
            self._abrir_camara()
        else:                  # se volvio del menu: los widgets de la ficha son nuevos
            self._actualizar_ficha()
        self._refrescar_paso()
        self._refrescar_modos()
        self._tick()
        self.iniciar()

    # --- camara ---

    def _abrir_camara(self) -> None:
        from tkinter import messagebox
        try:
            self.cam = open_camera(self.cfg)
        except UC480Error as e:
            if not messagebox.askyesno("Sin camara", f"{e}\n\n¿Seguir en modo demo?"):
                self.lbl_cam.config(text="sin camara")
                return
            from dataclasses import replace
            self.cfg = replace(self.cfg, demo=True)
            self.cam = open_camera(self.cfg)
        self.realce_on, aviso = restaurar_ultimos(self.cam, self.cfg)
        self.var_realce.set(self.realce_on)
        self.root.title(f"Polarimetro - {self.cam.marca} {self.cam.model}")
        self._actualizar_ficha()
        if aviso:
            actual = self.lbl_aviso.cget("text")
            self.lbl_aviso.config(text=f"{aviso}\n{actual}" if actual else aviso)

    def _cambiar_realce(self) -> None:
        self.realce_on = bool(self.var_realce.get())
        if not self.realce_on:
            self.chk_realce.config(text="Realzar en pantalla")
        if self.cam is not None:
            guardar_ultimos(self.cam, self.realce_on)

    def _actualizar_ficha(self) -> None:
        cam = self.cam
        if cam is None:
            return
        self.lbl_cam.config(
            text=f"{ficha_camara(cam)}\n{cam.width}x{cam.height}   "
                 f"exp {cam.exposure_ms:.2f} ms   {texto_negro(cam)}\n"
                 f"ganancia {texto_ganancias(cam)}",
            foreground=CYBER["neon2"] if self.cfg.demo else CYBER["ok"])
        avisos = avisos_no_lineales(cam.valores)
        # Stokes se calcula con diferencias de intensidad: sin linealidad no sirve.
        textos = ["Fuera de la cadena lineal, los Stokes no valen: " + ", ".join(avisos)
                  if avisos else "", aviso_de_offset(cam.valores["negro"], self.dark)]
        self.lbl_aviso.config(text="\n".join(t for t in textos if t))

    def ajuste_aplicado(self, clave: str, res) -> None:
        """El hilo de captura aplico un ajuste: se refresca la ficha."""
        if self.cam is not None:
            guardar_ultimos(self.cam, self.realce_on)
        self._actualizar_ficha()
        if isinstance(res, Exception):
            self.lbl_aviso.config(text=str(res))
        elif clave == ColaAjustes.AUTOLUZ and not self.medidas:
            texto = str(res)
            if self.dark is not None and self.cam.luz_cambio:
                # Se aplica siempre que exista: con otros ajustes falsearia los Stokes.
                self.dark = None
                texto += " Dark frame quitado: ya no corresponde."
            aviso = aviso_de_offset(self.cam.valores["negro"], self.dark)
            self.lbl_aviso.config(text=f"{texto} {aviso}".strip())
        elif self.medidas and self.paso_actual < len(self.pasos):
            # Las cuatro fotos tienen que salir de la misma cadena de imagen.
            self.lbl_aviso.config(text="Cambiaste un ajuste con la serie empezada: "
                                       "repite las medidas ya tomadas.")

    def detectar(self) -> None:
        """Vuelve a buscar camaras de las dos marcas y engancha la que haya.

        La camara propia se cierra primero: abierta, retiene su DLL y la de la
        otra marca no se podria ni cargar.
        """
        from dataclasses import replace
        from tkinter import messagebox
        self.detener()
        if self.cam is not None:
            guardar_ultimos(self.cam, self.realce_on)
            self.cam.close()
            self.cam = None
        try:
            camaras = detectar_camaras(self.cfg.driver)
        except UC480Error as e:
            avisar_sin_camara(self.root, str(e))
            camaras = []
        else:
            if not camaras:
                avisar_sin_camara(self.root)
        if camaras:
            self.cfg = replace(self.cfg, demo=False)
        self._abrir_camara()
        if camaras and self.cam is not None and not self.cfg.demo:
            messagebox.showinfo("Deteccion", "Conectada:\n" + "\n".join(
                f"  - {describir_camara(c)}" for c in camaras))
        self.iniciar()

    def iniciar(self) -> None:
        if self.cam is None or self.corriendo.is_set():
            return
        self.cam.reanudar()
        self.corriendo.set()
        self.hilo = self.threading.Thread(target=self._bucle, daemon=True)
        self.hilo.start()

    def detener(self) -> None:
        self.corriendo.clear()
        if self.cam is not None:
            self.cam.cancelar()         # por si esta esperando un trigger externo
        hilo, self.hilo = self.hilo, None
        if hilo is not None:
            hilo.join(timeout=5.0)

    def _bucle(self) -> None:
        while self.corriendo.is_set():
            cam, cfg = self.cam, self.cfg
            if cam is None:
                return
            self.cola.drenar(cam)
            prom = Promedio()
            for _ in range(cfg.average):
                if not self.corriendo.is_set():
                    return
                try:
                    prom.agregar(cam.grab())
                except CapturaCancelada:
                    return
                except UC480Error:
                    pass
            f = prom.resultado()
            if f is None:
                continue
            f = apply_dark(f, self.dark, en_sitio=True)
            with self.lock:
                self.frame = f

    # --- serie de medidas ---

    def _refrescar_paso(self) -> None:
        """Escribe la instruccion de montaje del paso que toca."""
        listo = len(self.medidas) == len(self.pasos)
        if listo:
            self.lbl_paso.config(text="serie completa")
            self.lbl_montaje.config(
                text=f"Ya estan las {len(self.pasos)} medidas.\nPodes repetir alguna o exportar.")
        else:
            paso = self.pasos[self.paso_actual]
            self.lbl_paso.config(text=f"MEDIDA {paso.n} de {len(self.pasos)}")
            if self.metodo == "dinamico":
                self.lbl_montaje.config(
                    text=f"Cuarto de onda (gira):\n  {paso.qwp}\n\n"
                         f"Polarizador lineal (fijo):\n  0 grados\n\n{paso.formula}")
            else:
                self.lbl_montaje.config(
                    text=f"Cuarto de onda:\n  {paso.qwp}\n\n"
                         f"Polarizador lineal (analizador):\n  {paso.analizador:.0f} grados\n\n"
                         f"{paso.formula}")
        self.btn_tomar.config(state="disabled" if listo else "normal")
        self.btn_repetir.config(state="normal" if self.medidas else "disabled")
        if self.btn_exportar is not None and not self.calibrando:
            self.btn_exportar.config(state="normal" if listo else "disabled")
        if self.calibrando:
            self._refrescar_cal()

        self.tabla.delete(*self.tabla.get_children())
        for i, paso in enumerate(self.pasos):
            estado = ("tomada" if paso.n in self.medidas else
                      "<- ahora" if i == self.paso_actual and not listo else "pendiente")
            qwp = paso.qwp.replace("eje rapido a ", "").split(",")[0]
            self.tabla.insert("", "end", iid=str(paso.n), values=(
                paso.n, qwp, f"{paso.analizador:.0f}d", estado))
        if not listo:
            self.tabla.see(str(self.pasos[self.paso_actual].n))

    def tomar(self) -> None:
        from tkinter import messagebox
        with self.lock:
            f = None if self.frame is None else self.frame.copy()
        if f is None:
            messagebox.showinfo("Sin imagen", "Inicia el visor primero.")
            return
        paso = self.pasos[self.paso_actual]
        # Se guarda la intensidad escalar: los Stokes se definen sobre la
        # potencia total, no sobre cada canal de color por separado.
        intensidad = f.mean(axis=2) if f.ndim == 3 else f
        previas = [m for n, m in self.medidas.items() if n != paso.n]
        if not serie_compatible(intensidad, previas):
            messagebox.showerror(
                "Tamano distinto",
                "Esta foto no tiene el tamano de las anteriores: cambio el binning o "
                "el submuestreo. Vuelve a ese ajuste o repite la serie.")
            return
        self.medidas[paso.n] = intensidad
        if self.paso_actual < len(self.pasos) - 1:
            self.paso_actual += 1
        self._recalcular()
        self._refrescar_paso()

    def repetir(self) -> None:
        """Vuelve al ultimo paso tomado para medirlo de nuevo."""
        if not self.medidas:
            return
        n = max(self.medidas)
        del self.medidas[n]
        self.paso_actual = n - 1
        self._recalcular()
        self._refrescar_paso()

    def _recalcular(self) -> None:
        """Rearma la imagen de polarizacion con lo que haya medido hasta ahora.

        Con las tres primeras ya se puede mostrar la parte lineal; S3 recien
        aparece con la cuarta, asi que hasta entonces se pasa como cero y se
        avisa que lo que se ve es solo la polarizacion lineal.
        """
        self._version += 1          # invalida los mapas cacheados
        self._cache.clear()
        if self.metodo == "dinamico":
            self._recalcular_dinamico()
            return
        if len(self.medidas) < 3:
            self.params = None
            self.lbl_pol.config(
                text=f"faltan {3 - len(self.medidas)} medidas para la parte lineal")
            return
        i1, i2, i3 = (self.medidas[n] for n in (1, 2, 3))
        completa = 4 in self.medidas
        i4 = (self.medidas[4] if completa
              else cuarta_medida_sin_circular(i1, i2, i3, self.retardo))   # S3 = 0
        if completa and self._cal_activa():
            stokes, _res = stokes_con_matriz([i1, i2, i3, i4], self.calibracion["matriz"])
            self.params = parametros(stokes)
            self._mostrar_resumen("completa, calibrada")
            return
        self.params = parametros(stokes_desde_intensidades(i1, i2, i3, i4, self.retardo))
        self._mostrar_resumen("completa: S0..S3 con circular" if completa
                              else "parcial: falta la medida 4, S3 = 0")

    def _recalcular_dinamico(self) -> None:
        """Ajusta los Stokes con las tomas que haya, si ya alcanzan para separarlos.

        No hace falta esperar la serie entera: en cuanto las tomas hechas separan
        los cuatro parametros se muestra la imagen, y mejora con cada toma.
        """
        tomadas = sorted(self.medidas)
        angulos = [self.angulos[n - 1] for n in tomadas]
        if len(tomadas) < 4 or problema_de_tomas(angulos, self.retardo):
            self.params = None
            self.lbl_pol.config(
                text=f"{len(tomadas)} de {len(self.pasos)} tomas: todavia no alcanzan "
                     "para separar S0..S3", foreground=CYBER["tenue"])
            return
        fotos = [self.medidas[n] for n in tomadas]
        calibrada = False
        if self._cal_activa():
            w = np.asarray(self.calibracion["matriz"])[[n - 1 for n in tomadas]]
            sv = np.linalg.svd(w, compute_uv=False)
            calibrada = sv[-1] > sv[0] / COND_MAX
        if calibrada:
            stokes, residuo = stokes_con_matriz(fotos, w)
        else:
            stokes, residuo = stokes_dinamico(fotos, angulos, self.retardo)
        self.params = parametros(stokes)
        val = self._pixeles_con_senal()
        res = float(np.nanmean(residuo[val])) if val is not None and val.any() else 0.0
        texto = ("completa" if len(tomadas) == len(self.pasos)
                 else f"parcial: {len(tomadas)} de {len(self.pasos)} tomas")
        if calibrada:
            texto += ", calibrada"
        aviso = (f"\nresiduo del ajuste {res * 100:.1f}%: revisa los angulos de la lamina "
                 "o si la luz cambio" if res > UMBRAL_RESIDUO else "")
        self._mostrar_resumen(f"{texto}, residuo {res * 100:.1f}%", aviso)

    def _pixeles_con_senal(self) -> np.ndarray | None:
        p = self.params
        return p["S0"] > np.nanmax(p["S0"]) * UMBRAL_SENAL if np.nanmax(p["S0"]) > 0 else None

    def _mostrar_resumen(self, estado: str, aviso: str = "") -> None:
        """DOLP y azimut medios, y los avisos de que la serie no es consistente."""
        p = self.params
        val = self._pixeles_con_senal()
        hay = val is not None and val.any()
        dolp = float(np.nanmean(p["DOLP"][val])) if hay else 0.0
        azim = float(np.nanmean(p["azimut"][val])) if hay else 0.0
        # Un DOP mayor que 1 es fisicamente imposible: si aparece, las fotos no
        # corresponden al mismo estado. Tipicamente porque la luz cambio entre
        # tomas, algo se movio, o hubo pixeles saturados.
        dop_max = float(np.nanmax(p["DOP"][val])) if hay else 0.0
        retardo_malo = aviso_de_retardo(self.retardo, self.metodo)
        if retardo_malo:
            aviso += "\n" + retardo_malo
        if dop_max > 1.05:
            aviso += ("\n¡DOP max %.2f > 1! imposible: luz variable, algo se movio "
                      "o saturacion" % dop_max)
        self.lbl_pol.config(
            text=f"DOLP medio {dolp:.3f}   azimut medio {azim:.1f} deg\n{estado}{aviso}",
            foreground=CYBER["alerta"] if aviso else CYBER["tenue"])

    # --- calibracion: estados de referencia ---

    def _montaje_actual(self) -> str:
        return ("calibracion-" if self.calibrando else "") + self.metodo

    def _ventana_esquema(self) -> None:
        """El esquema del montaje de esta serie, en una ventana aparte que puede quedar abierta."""
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title("Esquema del montaje")
        top.configure(background=CYBER["fondo"])
        top.geometry("940x320")
        lienzo = tk.Canvas(top, background=CYBER["hundido"], highlightthickness=0)
        lienzo.pack(fill="both", expand=True, padx=8, pady=8)
        montaje = self._montaje_actual()
        lienzo.bind("<Configure>", lambda _e: dibujar_esquema(lienzo, montaje))
        self.win_esquema = top

    # --- esfera de Poincare (tercera vista) ---

    def abrir_esfera(self) -> None:
        """Abre la esfera de Poincare en su ventana: promedio del haz o nube de pixeles."""
        tk, ttk = self.tk, self.ttk
        if self.win_esfera is not None and self.win_esfera.winfo_exists():
            self.win_esfera.lift()
            return
        top = tk.Toplevel(self.root)
        top.title("Esfera de Poincare")
        top.configure(background=CYBER["fondo"])
        top.geometry("560x680")
        top.minsize(380, 460)
        top.protocol("WM_DELETE_WINDOW", self._cerrar_esfera)
        self.win_esfera = top
        barra = ttk.Frame(top, padding=(10, 8, 10, 0))
        barra.pack(fill="x")
        ttk.Label(barra, text="ESFERA DE POINCARE", font=("Consolas", 10, "bold"),
                  foreground=CYBER["neon2"]).pack(side="left")
        ttk.Button(barra, text="Reiniciar vista", command=self._reiniciar_esfera).pack(side="right")
        opciones = ttk.Frame(top, padding=(10, 6, 10, 0))
        opciones.pack(fill="x")
        self.btns_esfera = {}
        for texto, valor in (("Promedio", "promedio"), ("Pixeles", "pixeles")):
            b = ttk.Button(opciones, text=texto, command=lambda v=valor: self._cambiar_modo_esfera(v))
            b.pack(side="left", fill="x", expand=True, padx=(0, 4))
            self.btns_esfera[valor] = b
        self._marcar_modo_esfera()
        vista = ttk.Frame(top, padding=(10, 4, 10, 0))
        vista.pack(fill="x")
        ttk.Button(vista, text="-", width=3,
                   command=lambda: self._zoom_esfera(1 / 1.3)).pack(side="left", padx=(0, 2))
        ttk.Button(vista, text="+", width=3,
                   command=lambda: self._zoom_esfera(1.3)).pack(side="left", padx=(0, 6))
        self.btn_auto_giro = ttk.Button(vista, text="Girar", command=self._alternar_auto_giro)
        self.btn_auto_giro.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(vista, text="Desde el polo",
                   command=lambda: self._vista_esfera(self.vista_esfera[0], 90.0)
                   ).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(vista, text="Desde el ecuador",
                   command=lambda: self._vista_esfera(self.vista_esfera[0], 0.0)
                   ).pack(side="left", fill="x", expand=True)
        self.canvas_esfera = tk.Canvas(top, background=CYBER["hundido"], highlightthickness=1,
                                       highlightbackground=CYBER["borde"], cursor="fleur")
        self.canvas_esfera.pack(fill="both", expand=True, padx=10, pady=8)
        self.lbl_esfera = ttk.Label(top, text="", font=("Consolas", 9), justify="left",
                                    foreground=CYBER["texto"], wraplength=520)
        self.lbl_esfera.pack(anchor="w", padx=10)
        ttk.Label(top, text="arrastra: girar - rueda: zoom - boton derecho o Mayus+arrastrar: mover\n"
                            "doble click: vista inicial\n"
                            "promedio: el haz entero, sin el fondo negro (punto adentro si DOP < 1)\n"
                            "pixeles: un punto por pixel del haz, mas brillante donde hay mas",
                  font=("Consolas", 8), foreground=CYBER["tenue"], justify="left"
                  ).pack(anchor="w", padx=10, pady=(2, 8))
        self.canvas_esfera.bind("<ButtonPress-1>", self._esfera_inicio_giro)
        self.canvas_esfera.bind("<B1-Motion>", self._esfera_giro)
        self.canvas_esfera.bind("<Double-Button-1>", lambda _e: self._reiniciar_esfera())
        self.canvas_esfera.bind("<MouseWheel>", self._esfera_rueda)
        self.canvas_esfera.bind("<Button-4>", lambda e: self._esfera_rueda(e, 1))
        self.canvas_esfera.bind("<Button-5>", lambda e: self._esfera_rueda(e, -1))
        self.canvas_esfera.bind("<ButtonPress-3>", self._esfera_inicio_giro)
        self.canvas_esfera.bind("<B3-Motion>", self._esfera_mover)
        self.canvas_esfera.bind("<Configure>", lambda _e: self._dibujar_esfera())
        self._esfera_id = None
        self._esfera_clave = None
        self._dibujar_esfera()

    def _cerrar_esfera(self) -> None:
        self._parar_auto_giro()
        win = getattr(self, "win_esfera", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        self.win_esfera = None

    def _cambiar_modo_esfera(self, modo: str) -> None:
        self.modo_esfera = modo
        self._marcar_modo_esfera()
        self._dibujar_esfera()

    def _marcar_modo_esfera(self) -> None:
        """La opcion activa se ve como el resto de los botones de modo: Neon y 'ON'."""
        for modo, b in self.btns_esfera.items():
            activo = modo == self.modo_esfera
            b.config(text=f"{modo.capitalize()}{'  ON' if activo else ''}",
                     style="Neon.TButton" if activo else "TButton")

    def _reiniciar_esfera(self) -> None:
        self.vista_esfera = list(VISTA_ESFERA)
        self.zoom_esfera, self.pan_esfera = 1.0, [0.0, 0.0]
        self._parar_auto_giro()
        self._dibujar_esfera()

    def _vista_esfera(self, azimut: float, elevacion: float) -> None:
        self.vista_esfera = [azimut, elevacion]
        self._dibujar_esfera()

    def _esfera_inicio_giro(self, ev) -> None:
        self._giro_desde = (ev.x, ev.y)

    def _esfera_giro(self, ev) -> None:
        """Arrastrar con el boton izquierdo gira la esfera; con Mayus la mueve."""
        if ev.state & 0x1:
            self._esfera_mover(ev)
            return
        x0, y0 = getattr(self, "_giro_desde", (ev.x, ev.y))
        self.vista_esfera[0] = (self.vista_esfera[0] + 0.6 * (ev.x - x0) + 180.0) % 360.0 - 180.0
        self.vista_esfera[1] = float(np.clip(self.vista_esfera[1] + 0.6 * (ev.y - y0), -90.0, 90.0))
        self._giro_desde = (ev.x, ev.y)
        self._dibujar_esfera()

    def _esfera_mover(self, ev) -> None:
        """Mueve la esfera dentro del cuadro, para mirar de cerca una zona de la nube."""
        x0, y0 = getattr(self, "_giro_desde", (ev.x, ev.y))
        rect = self._disp.get("_esfera_id")
        lado = rect[2] if rect else max(self.canvas_esfera.winfo_width(), 1)
        self.pan_esfera[0] += (ev.x - x0) / lado
        self.pan_esfera[1] += (ev.y - y0) / lado
        self._giro_desde = (ev.x, ev.y)
        self._dibujar_esfera()

    def _esfera_rueda(self, ev, paso: int | None = None) -> None:
        """La rueda acerca o aleja sin mover lo que esta bajo el cursor."""
        paso = paso if paso is not None else (1 if ev.delta > 0 else -1)
        rect = self._disp.get("_esfera_id")
        if rect:
            ox, oy, dw, dh = rect
            punto = ((ev.x - ox) / dw - 0.5, (ev.y - oy) / dh - 0.5)
        else:
            punto = (0.0, 0.0)
        self._zoom_esfera(1.2 ** paso, punto)

    def _zoom_esfera(self, factor: float, punto=(0.0, 0.0)) -> None:
        self.zoom_esfera, pan = acercar_vista(self.zoom_esfera, self.pan_esfera, punto, factor)
        self.pan_esfera = list(pan)
        self._dibujar_esfera()

    def _alternar_auto_giro(self) -> None:
        """Gira sola alrededor del eje S3, para ver la nube desde todos lados."""
        self.auto_giro = not self.auto_giro
        self.btn_auto_giro.config(text="Girar  ON" if self.auto_giro else "Girar",
                                  style="Neon.TButton" if self.auto_giro else "TButton")
        if self.auto_giro:
            self._paso_auto_giro()
        else:
            self._parar_auto_giro()

    def _paso_auto_giro(self) -> None:
        if not self.auto_giro or self.win_esfera is None or not self.win_esfera.winfo_exists():
            self._auto_giro_id = None
            return
        self.vista_esfera[0] = (self.vista_esfera[0] + 2.0 + 180.0) % 360.0 - 180.0
        self._dibujar_esfera()
        self._auto_giro_id = self.root.after(40, self._paso_auto_giro)

    def _parar_auto_giro(self) -> None:
        self.auto_giro = False
        if self._auto_giro_id is not None:
            self.root.after_cancel(self._auto_giro_id)
            self._auto_giro_id = None
        btn = getattr(self, "btn_auto_giro", None)
        if btn is not None and btn.winfo_exists():
            btn.config(text="Girar", style="TButton")

    def _datos_esfera(self):
        """(mascara, promedio, puntos) de la medida actual, cacheados por version."""
        if self.params is None:
            return None
        if self._cache_esfera.get("version") != self._version:
            try:
                mascara = mascara_del_haz(self.params["S0"])
                promedio = estado_promedio(self.params, mascara)
                puntos = puntos_en_esfera(self.params, mascara)
            except ValueError:
                mascara = promedio = None
                puntos = np.zeros((0, 3))
            self._cache_esfera = {"version": self._version, "datos": (mascara, promedio, puntos)}
        return self._cache_esfera["datos"]

    def _dibujar_esfera(self) -> None:
        c = getattr(self, "canvas_esfera", None)
        if self.win_esfera is None or c is None or not c.winfo_exists():
            return
        cw, ch = c.winfo_width(), c.winfo_height()
        if cw < 50 or ch < 50:
            return
        datos = self._datos_esfera()
        if datos is None:
            c.delete("all")
            self._esfera_id = None
            c.create_text(cw / 2, ch / 2, fill=CYBER["tenue"], font=("Consolas", 9),
                          text="faltan medidas: la esfera aparece con las primeras")
            self.lbl_esfera.config(text="")
            self._esfera_clave = None
            return
        _mascara, promedio, puntos = datos
        tam = int(max(240, min(cw, ch, 700)))
        img = vista_poincare(puntos, promedio, self.modo_esfera, self.vista_esfera[0],
                             self.vista_esfera[1], tam, self.zoom_esfera, tuple(self.pan_esfera))
        if getattr(self, "_esfera_id", None) is None:
            c.delete("all")
        self._pintar(c, img, "_esfera_id")
        self.lbl_esfera.config(text=texto_esfera(promedio, len(puntos), self.modo_esfera))
        self._esfera_clave = (self._version, self.modo_esfera, tuple(self.vista_esfera),
                              self.zoom_esfera, tuple(self.pan_esfera), cw, ch)

    def _actualizar_esfera(self) -> None:
        """Desde el bucle de dibujo: la esfera sigue a la imagen cuando entra una medida."""
        c = getattr(self, "canvas_esfera", None)
        if self.win_esfera is None:
            return
        if not self.win_esfera.winfo_exists() or c is None:
            self.win_esfera = None
            return
        clave = (self._version, self.modo_esfera, tuple(self.vista_esfera), self.zoom_esfera,
                 tuple(self.pan_esfera), c.winfo_width(), c.winfo_height())
        if clave != self._esfera_clave:
            self._dibujar_esfera()

    def _cal_activa(self) -> bool:
        """Las medidas usan la W calibrada si hay una de esta misma serie y se pidio."""
        return (not self.calibrando and self.usar_cal
                and calibracion_aplica(self.calibracion, self.metodo, self.angulos))

    def _cambiar_usar_cal(self) -> None:
        self.usar_cal = bool(self.var_usar_cal.get())
        self._recalcular()

    def _panel_calibracion(self, izq) -> None:
        """Lectura del polarimetro de referencia y botones para juntar los estados."""
        tk, ttk = self.tk, self.ttk
        f = ttk.LabelFrame(izq, text="Estado de referencia", padding=6)
        f.pack(fill="x", pady=(8, 0))
        self.lbl_cal_estado = ttk.Label(f, text="", font=("Consolas", 10, "bold"),
                                        foreground=CYBER["neon"], justify="left", wraplength=280)
        self.lbl_cal_estado.pack(anchor="w")
        self.lbl_cal_como = ttk.Label(f, text="", font=("Consolas", 8), foreground=CYBER["tenue"],
                                      justify="left", wraplength=280)
        self.lbl_cal_como.pack(anchor="w", pady=(2, 6))
        ttk.Label(f, text="lectura del polarimetro de referencia:",
                  font=("Consolas", 8)).pack(anchor="w")
        rejilla = ttk.Frame(f)
        rejilla.pack(fill="x", pady=(2, 0))
        self.var_ref_azimut = tk.StringVar()
        self.var_ref_elip = tk.StringVar()
        self.var_ref_dop = tk.StringVar(value="1")
        for i, (texto, var) in enumerate((("azimut (grados)", self.var_ref_azimut),
                                          ("elipticidad (grados)", self.var_ref_elip),
                                          ("DOP (0 a 1)", self.var_ref_dop))):
            ttk.Label(rejilla, text=texto, font=("Consolas", 8)).grid(row=i, column=0,
                                                                     sticky="w", pady=1)
            ttk.Entry(rejilla, width=9, textvariable=var).grid(row=i, column=1, sticky="e",
                                                               padx=(8, 0), pady=1)
        rejilla.columnconfigure(1, weight=1)
        self.btn_guardar_estado = ttk.Button(f, text="Guardar estado", style="Neon.TButton",
                                             command=self._guardar_estado_cal)
        self.btn_guardar_estado.pack(fill="x", pady=(6, 0))
        self.btn_repetir_serie = ttk.Button(f, text="Repetir la serie de este estado",
                                            command=self._repetir_serie_cal)
        self.btn_repetir_serie.pack(fill="x", pady=(4, 0))
        self.btn_descartar_estado = ttk.Button(f, text="Repetir el estado anterior",
                                               command=self._repetir_estado_anterior)
        self.btn_descartar_estado.pack(fill="x", pady=(4, 0))
        self.btn_calcular_cal = ttk.Button(f, text="Calcular calibracion",
                                           command=self._calcular_calibracion)
        self.btn_calcular_cal.pack(fill="x", pady=(4, 0))
        self.lbl_cal = ttk.Label(f, text="", font=("Consolas", 8), justify="left",
                                 wraplength=280)
        self.lbl_cal.pack(anchor="w", pady=(6, 0))
        self.lbl_cal_aviso = ttk.Label(f, text="", font=("Consolas", 8), justify="left",
                                       wraplength=280, foreground=CYBER["alerta"])
        self.lbl_cal_aviso.pack(anchor="w")

    def _refrescar_cal(self) -> None:
        ses = self.sesion_cal
        k = len(ses["estados"])
        listo = len(self.medidas) == len(self.pasos)
        nombre, como = (ESTADOS_SUGERIDOS[k] if k < len(ESTADOS_SUGERIDOS)
                        else ("extra", "cualquier otro estado: eliptico, lineal a 22.5..."))
        self.lbl_cal_estado.config(text=f"ESTADO {k + 1}: {nombre}")
        self.lbl_cal_como.config(
            text=f"sugerido: {como}\n1) mide con el polarimetro de referencia  2) retiralo  "
                 "3) toma la serie de la camara  4) escribe la lectura y guarda")
        if listo:
            self.lbl_montaje.config(text="Serie completa para este estado.\nEscribe la lectura "
                                         "del polarimetro de referencia y pulsa 'Guardar estado'.")
        self.btn_guardar_estado.config(state="normal" if listo else "disabled")
        self.btn_descartar_estado.config(state="normal" if k else "disabled")
        self.btn_repetir_serie.config(state="normal" if self.medidas else "disabled")
        problema = (problema_de_estados(ses["estados"]) if k
                    else f"faltan estados: minimo {MIN_ESTADOS_CAL}, recomendados 7")
        self.btn_calcular_cal.config(state="disabled" if problema else "normal")
        lista = "\n".join(f"  {n}: az {psi:.1f}  elip {chi:+.1f}  DOP {dop:.3f}"
                          for n, (psi, chi, dop) in zip(ses["nombres"],
                                                        (_lectura(x) for x in ses["estados"])))
        cierre = problema or ("listo para calcular" + (
            "" if k >= 7 else "\n(con 7 o mas estados se hace validacion cruzada)"))
        self.lbl_cal.config(text=(f"guardados {k} (en ejes de la camara):\n{lista}\n\n"
                                  if k else "") + cierre,
                            foreground=CYBER["tenue"] if problema else CYBER["ok"])

    def _guardar_estado_cal(self) -> None:
        from tkinter import messagebox
        ses = self.sesion_cal
        try:
            leer = lambda v: float(v.get().replace(",", "."))     # noqa: E731
            s = stokes_de_lectura(leer(self.var_ref_azimut), leer(self.var_ref_elip),
                                  leer(self.var_ref_dop), ses["desfase"], ses["invertir"])
        except ValueError as e:
            messagebox.showerror("Lectura de referencia",
                                 f"Revisa azimut, elipticidad y DOP.\n{e}")
            return
        try:
            medias, aviso = intensidades_del_haz([self.medidas[p.n] for p in self.pasos])
        except ValueError as e:
            messagebox.showerror("Serie sin luz", str(e))
            return
        if aviso and not messagebox.askyesno("Saturacion", f"{aviso}.\n¿Guardar este estado igual?"):
            return
        k = len(ses["estados"])
        ses["nombres"].append(ESTADOS_SUGERIDOS[k][0] if k < len(ESTADOS_SUGERIDOS)
                              else f"extra {k + 1}")
        ses["estados"].append(s)
        ses.setdefault("lecturas", []).append(
            (leer(self.var_ref_azimut), leer(self.var_ref_elip), leer(self.var_ref_dop)))
        ses["intensidades"].append(medias)
        ses["calculada"] = False
        self.var_ref_azimut.set("")
        self.var_ref_elip.set("")
        self.lbl_cal_aviso.config(text=aviso)
        self.medidas.clear()
        self.paso_actual = 0
        self._recalcular()
        self._refrescar_paso()

    def _repetir_serie_cal(self) -> None:
        """Vuelve a la primera foto del estado en curso: la serie se mide otra vez."""
        self.medidas.clear()
        self.paso_actual = 0
        self.lbl_cal_aviso.config(text="")
        self._recalcular()
        self._refrescar_paso()

    def _repetir_estado_anterior(self) -> None:
        """Descarta el ultimo estado guardado y lo deja listo para medirlo de nuevo.

        La lectura de referencia vuelve a los campos: si lo que estaba mal era un
        numero escrito, se corrige sin medir otra vez la referencia.
        """
        lectura = quitar_ultimo_estado(self.sesion_cal)
        if lectura is not None:
            for var, valor in zip((self.var_ref_azimut, self.var_ref_elip, self.var_ref_dop),
                                  lectura):
                var.set(f"{valor:g}")
        self._repetir_serie_cal()

    def _calcular_calibracion(self) -> None:
        from tkinter import messagebox
        ses = self.sesion_cal
        self.root.config(cursor="watch")
        self.root.update_idletasks()
        try:
            cam = self.cam
            camara = (f"{cam.marca} {cam.model} {getattr(cam, 'serie', '')}".strip()
                      if cam is not None else "")
            cal = crear_calibracion(self.metodo, self.angulos, self.retardo,
                                    ses["intensidades"], ses["estados"], ses["nombres"], camara)
            cal["desfase_referencia"] = ses["desfase"]
            cal["invertir_s3"] = ses["invertir"]
            informe = informe_calibracion(ses["intensidades"], ses["estados"], cal["matriz"],
                                          matriz_nominal(self.metodo, self.angulos, self.retardo))
        except (ValueError, np.linalg.LinAlgError) as e:
            messagebox.showerror("No se pudo calibrar", str(e))
            return
        finally:
            self.root.config(cursor="")
        ruta = None
        try:
            ruta = guardar_calibracion(cal)
        except OSError as e:
            messagebox.showerror("No se pudo guardar la calibracion", str(e))
        ses["calculada"] = True
        self.calibracion = cal
        self._pantalla_resultado_cal(cal, informe, ruta)

    def _pantalla_resultado_cal(self, cal: dict, informe: list[dict], ruta) -> None:
        tk, ttk = self.tk, self.ttk
        self.detener()
        self._limpiar()
        marco = ttk.Frame(self.contenedor, padding=16)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text="RESULTADO DE LA CALIBRACION", font=("Consolas", 16, "bold"),
                  foreground=CYBER["neon"]).pack(anchor="w")
        ttk.Label(marco, text=describir_calibracion(cal)
                  + (f"\nguardada y activa: {ruta}" if ruta else "\nNO se pudo guardar"),
                  foreground=CYBER["ok"] if ruta else CYBER["alerta"], font=("Consolas", 9),
                  justify="left").pack(anchor="w", pady=(4, 8))
        fila = ttk.Frame(marco)
        fila.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(fila, text="< medir mas estados", command=self._pantalla_medida).pack(side="left")
        ttk.Button(fila, text="Ir al menu", command=self._pantalla_metodos).pack(side="left",
                                                                                padx=(6, 0))
        ttk.Button(fila, text="Exportar copia...",
                   command=lambda: self._exportar_calibracion(cal, informe)).pack(side="left",
                                                                                  padx=(6, 0))
        ttk.Button(fila, text="Medir con esta calibracion", style="Neon.TButton",
                   command=self._medir_calibrado).pack(side="right")
        caja = ttk.Frame(marco)
        caja.pack(fill="both", expand=True)
        texto = tk.Text(caja, wrap="none", font=("Consolas", 9), background=CYBER["panel"],
                        foreground=CYBER["texto"], relief="flat", padx=10, pady=8,
                        highlightthickness=0)
        barra = ttk.Scrollbar(caja, orient="vertical", command=texto.yview)
        texto.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        texto.pack(side="left", fill="both", expand=True)
        texto.insert("end", texto_informe(cal, informe))
        texto.config(state="disabled")

    def _medir_calibrado(self) -> None:
        self.calibrando, self.sesion_cal = False, None
        self.usar_cal = True
        self._pantalla_medida()

    def _exportar_calibracion(self, cal: dict, informe: list[dict]) -> None:
        from tkinter import filedialog, messagebox
        carpeta = filedialog.askdirectory(title="Carpeta donde copiar la calibracion")
        if not carpeta:
            return
        sello = time.strftime("%Y%m%d_%H%M%S")
        try:
            j = guardar_calibracion(cal, Path(carpeta) / f"calibracion_{sello}.json")
            t = Path(carpeta) / f"calibracion_{sello}_informe.txt"
            t.write_text(texto_informe(cal, informe), encoding="utf-8")
        except OSError as e:
            messagebox.showerror("No se pudo exportar", str(e))
            return
        messagebox.showinfo("Exportado", f"{j.name}\n{t.name}")

    # --- modos de visualizacion ---

    def alternar_estados(self) -> None:
        self.modo_estados = not self.modo_estados
        self._refrescar_modos()

    def alternar_elipse(self) -> None:
        self.modo_elipse = not self.modo_elipse
        if not self.modo_elipse:
            self.pixel_sel = None
        self._refrescar_modos()

    def _refrescar_modos(self) -> None:
        self.btn_estados.config(
            text=f"Mapa de estados{'  ON' if self.modo_estados else ''}",
            style="Neon.TButton" if self.modo_estados else "TButton")
        self.btn_elipse.config(
            text=f"Elipse por pixel{'  ON' if self.modo_elipse else ''}",
            style="Neon.TButton" if self.modo_elipse else "TButton")
        # Se reempaquetan los tres en orden para conservar la posicion. Con la
        # leyenda a la vista sobra la linea explicativa: la leyenda se explica
        # sola y el alto hace falta.
        self.lbl_modo.pack_forget()
        self.canvas_elipse.pack_forget()
        self.canvas_leyenda.pack_forget()
        if not self.modo_estados:
            self.lbl_modo.config(text="tono = azimut   saturacion = DOLP\n"
                                      "brillo = intensidad S0")
            self.lbl_modo.pack(anchor="w", pady=(2, 0))
        if self.modo_elipse:
            self.canvas_elipse.pack(fill="x", pady=(6, 0))
        if self.modo_estados:
            self.canvas_leyenda.pack(fill="x", pady=(4, 0))
        self.root.after_idle(self._dibujar_auxiliares)

    def _mapa_pol(self) -> np.ndarray:
        """Imagen de polarizacion del modo activo, cacheada por version."""
        clave = ("mapa", self._version, self.modo_estados)
        if clave not in self._cache:
            self._cache.clear()
            self._cache[clave] = (imagen_estados(self.params) if self.modo_estados
                                  else imagen_falso_color(self.params))
        return self._cache[clave]

    def _codigos(self) -> np.ndarray:
        clave = ("cod", self._version)
        if clave not in self._cache:
            self._cache[clave] = clasificar(self.params)
        return self._cache[clave]

    def _on_click_pol(self, ev) -> None:
        """Elige el pixel cuya elipse se dibuja."""
        rect = self._disp.get("_pol_id")
        if not self.modo_elipse or self.params is None or not rect:
            return
        ox, oy, dw, dh = rect
        alto, ancho = self.params["S0"].shape[:2]
        x, y = int((ev.x - ox) * ancho / dw), int((ev.y - oy) * alto / dh)
        if 0 <= x < ancho and 0 <= y < alto:
            self.pixel_sel = (x, y)
            self._dibujar_elipse()

    def _dibujar_auxiliares(self) -> None:
        if self.modo_elipse and self.canvas_elipse.winfo_exists():
            self._dibujar_elipse()
        if self.modo_estados and self.canvas_leyenda.winfo_exists():
            self._dibujar_leyenda()

    def _dibujar_elipse(self) -> None:
        """Dibuja la elipse de polarizacion del pixel elegido."""
        c = self.canvas_elipse
        c.delete("all")
        cw, ch = c.winfo_width(), c.winfo_height()
        if cw < 40 or ch < 40:
            return
        cx, cy = cw / 2, ch / 2 + 6
        c.create_line(0, cy, cw, cy, fill=CYBER["borde"])
        c.create_line(cx, 12, cx, ch, fill=CYBER["borde"])

        if self.params is None or self.pixel_sel is None:
            c.create_text(cx, cy, text="click en la imagen de polarizacion",
                          fill=CYBER["tenue"], font=("Consolas", 8))
            return
        x, y = self.pixel_sel
        p = self.params
        s1, s2, s3 = (float(p[k][y, x]) for k in ("S1", "S2", "S3"))
        pts = elipse_puntos(s1, s2, s3)
        radio = float(np.abs(pts).max())
        if radio <= 0:
            c.create_text(cx, cy, text=f"({x},{y}) sin luz polarizada",
                          fill=CYBER["tenue"], font=("Consolas", 8))
            return

        k = (min(cw, ch) / 2 - 16) / radio
        # En pantalla la y crece hacia abajo; se invierte para que el sentido de
        # giro que se ve sea el real y no su espejo.
        coords = [v for px, py in pts for v in (cx + px * k, cy - py * k)]
        c.create_line(*coords, fill=CYBER["neon2"], width=2)
        # Flecha sobre el trazo: es lo que distingue derecha de izquierda.
        i = len(pts) // 8
        c.create_line(cx + pts[i, 0] * k, cy - pts[i, 1] * k,
                      cx + pts[i + 2, 0] * k, cy - pts[i + 2, 1] * k,
                      fill=CYBER["neon"], width=2, arrow="last")

        nombre = ESTADOS_CLASES[int(self._codigos()[y, x])][0]
        c.create_text(4, 2, anchor="nw", font=("Consolas", 8), fill=CYBER["neon"],
                      text=f"({x},{y})  {nombre}")
        dop = float(p["DOP"][y, x])
        c.create_text(4, ch - 4, anchor="sw", font=("Consolas", 8),
                      fill=CYBER["alerta"] if dop > 1.05 else CYBER["texto"],
                      text=f"azimut {p['azimut'][y, x]:.1f} deg   "
                           f"elipt {p['elipticidad'][y, x]:+.1f} deg\n"
                           f"DOP {dop:.3f}   "
                           f"giro {'derecha' if s3 >= 0 else 'izquierda'}")

    def _dibujar_leyenda(self) -> None:
        c = self.canvas_leyenda
        c.delete("all")
        cw = c.winfo_width()
        if cw < 40:
            return
        presentes = set(np.unique(self._codigos())) if self.params is not None else set()
        filas, ancho_col = 4, cw / 3
        for i, (nombre, (b, g, r)) in enumerate(ESTADOS_CLASES):
            px = 2 + (i // filas) * ancho_col
            py = 2 + (i % filas) * 14
            c.create_rectangle(px, py + 3, px + 10, py + 12,
                               fill=f"#{r:02x}{g:02x}{b:02x}", outline="")
            # Lo que no aparece en esta imagen se atenua, para no distraer.
            c.create_text(px + 14, py, anchor="nw", text=nombre, font=("Consolas", 7),
                          fill=CYBER["texto"] if i in presentes else CYBER["tenue"])

    # --- dibujo ---

    def _tick(self) -> None:
        self._tick_id = None
        t0 = time.perf_counter()
        if not self.canvas.winfo_exists():
            return                     # cambiamos de pantalla: el bucle termina
        with self.lock:
            f = self.frame
        # Solo con cuadro nuevo o cambio de vista: redibujar lo mismo le quitaba
        # procesador a la captura.
        # El nombre del canvas cambia al rehacer la pantalla, y ahi hay que redibujar.
        vista = (f is not None and f is self._ultimo_frame, self.realce_on, str(self.canvas),
                 self.canvas.winfo_width(), self.canvas.winfo_height())
        if f is not None and vista != self._ultima_vista:
            self._ultimo_frame, self._ultima_vista = f, (True,) + vista[1:]
            # Un frame reducido a la mitad alcanza: el canvas mide menos que eso.
            disp, realce = imagen_de_pantalla(f[::2, ::2], self.realce_on)
            self._pintar(self.canvas, disp, "_img_id")
            texto = f"Realzar en pantalla  x{realce:.1f}"
            if self.realce_on and self.chk_realce.cget("text") != texto:
                self.chk_realce.config(text=texto)
        if self.params is not None and self.canvas_pol.winfo_exists():
            mapa = self._mapa_pol()
            if self.modo_elipse and self.pixel_sel is not None:
                import cv2
                mapa = mapa.copy()
                cv2.drawMarker(mapa, self.pixel_sel, (255, 255, 255),
                               cv2.MARKER_CROSS, max(8, mapa.shape[1] // 40), 1)
            self._pintar(self.canvas_pol, mapa, "_pol_id")
        self._actualizar_esfera()
        procesar_ajustes(self)
        self._tick_id = self.root.after(
            espera_hasta_proximo(t0, time.perf_counter(), self.INTERVALO_MS), self._tick)

    def _pintar(self, canvas, bgr: np.ndarray, attr: str) -> None:
        """Escala el BGR al canvas y lo dibuja, igual que el visor de camara.py.

        attr nombra el atributo donde vive el id del item y la PhotoImage: hay
        que guardarla, porque si no queda referencia Tk la libera y el canvas
        se ve en blanco.
        """
        import cv2
        h, w = bgr.shape[:2]
        cw, ch = canvas.winfo_width(), canvas.winfo_height()
        if cw < 10 or ch < 10:
            return
        k = min(cw / w, ch / h)
        dw, dh = max(1, int(w * k)), max(1, int(h * k))
        disp = cv2.resize(bgr, (dw, dh), interpolation=cv2.INTER_AREA)
        foto = self.tk.PhotoImage(data=_ppm(disp[:, :, ::-1]))
        setattr(self, attr + "_foto", foto)
        ox, oy = (cw - dw) // 2, (ch - dh) // 2
        self._disp[attr] = (ox, oy, dw, dh)     # para mapear clicks a pixeles
        ident = getattr(self, attr)
        if ident is None:
            setattr(self, attr, canvas.create_image(ox, oy, anchor="nw", image=foto))
        else:
            canvas.itemconfigure(ident, image=foto)
            canvas.coords(ident, ox, oy)

    # --- exportar ---

    def exportar(self) -> None:
        from tkinter import filedialog, messagebox
        if self.params is None or len(self.medidas) < len(self.pasos):
            messagebox.showinfo("Faltan medidas",
                                f"Completa las {len(self.pasos)} medidas primero.")
            return
        carpeta = filedialog.askdirectory(title="Carpeta donde exportar")
        if not carpeta:
            return
        try:
            extra = {"retardo_deg": np.float64(self.retardo)}
            if self.metodo == "dinamico":
                extra["angulo_qwp_deg"] = self.angulos
            if self._cal_activa():
                # Queda dicho con que W salieron los Stokes.
                extra["matriz_calibracion"] = np.asarray(self.calibracion["matriz"])
            escritos = exportar(Path(carpeta), self.medidas, self.params,
                                self.var_formato.get(), extra)
        except (ValueError, OSError) as e:
            messagebox.showerror("No se pudo exportar", str(e))
            return
        self.lbl_export.config(text=f"{len(escritos)} archivos en {Path(carpeta).name}")
        messagebox.showinfo("Exportado", "\n".join(p.name for p in escritos))

    def cerrar(self) -> None:
        self._parar_tick()
        self.detener()
        if self.cam is not None:
            guardar_ultimos(self.cam, self.realce_on)
            self.cam.close()
        self.root.destroy()


def run_gui(cfg: Config) -> int:
    import tkinter as tk

    root = tk.Tk()
    try:
        _aplicar_estilo(root)
    except tk.TclError:
        pass
    PolarimetroGUI(root, cfg)
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse

    argv = sys.argv[1:] if argv is None else argv
    if argv:
        # Sin esto, en el .exe sin consola sys.stderr es None y --self-test se cae
        # sin decir nada en cuanto pytest escribe ahi.
        _enganchar_consola()
    p = argparse.ArgumentParser(
        description="Polarimetro de imagen para camaras Thorlabs DCx e IDS uEye.")
    p.add_argument("--demo", action="store_true", help="patron sintetico, sin hardware")
    p.add_argument("--driver", default="auto", choices=["auto", *sorted(DRIVERS)],
                   help="con que driver abrir; auto prueba los dos")
    p.add_argument("-a", "--average", type=int, default=4,
                   help="frames promediados por medida")
    p.add_argument("--self-test", action="store_true", help="corre los tests y sale")
    args = p.parse_args(argv)

    if args.self_test:
        import pytest
        ruta = (str(Path(sys._MEIPASS) / "polarimetro.py")
                if getattr(sys, "frozen", False) else __file__)
        return pytest.main(["-q", "--no-header", ruta])

    return run_gui(Config(demo=args.demo, average=args.average, driver=args.driver))


# --- tests ---------------------------------------------------------------
# Corren sin camara: `uv run polarimetro.py --self-test`

def test_serie_no_mezcla_fotos_de_distinto_tamano():
    grande, chica = np.zeros((1024, 1280)), np.zeros((512, 640))
    assert serie_compatible(grande, [])
    assert serie_compatible(grande, [np.ones((1024, 1280))])
    assert not serie_compatible(chica, [grande])


# Estados de referencia, Goldstein cap. 5. (S0, S1, S2, S3) normalizados.
ESTADOS = {
    "lineal horizontal": (1, 1, 0, 0),
    "lineal vertical": (1, -1, 0, 0),
    "lineal +45": (1, 0, 1, 0),
    "lineal -45": (1, 0, -1, 0),
    "circular derecha": (1, 0, 0, 1),
    "circular izquierda": (1, 0, 0, -1),
    "sin polarizar": (1, 0, 0, 0),
}


def test_un_offset_sin_restar_infla_s0_y_baja_el_dop():
    # Por lo que avisa aviso_de_offset: S1, S2 y S3 son diferencias y no lo notan.
    import pytest
    s = np.array([100.0, 100.0, 0.0, 0.0])          # lineal horizontal, DOP 1
    limpio = stokes_desde_intensidades(*_medir(s))
    medido = stokes_desde_intensidades(*(i + 10.0 for i in _medir(s)))
    assert medido[0] == pytest.approx(limpio[0] + 20.0)
    assert medido[1:] == pytest.approx(limpio[1:])
    assert aviso_de_offset(30, None) and "S0" in aviso_de_offset(30, None)
    assert aviso_de_offset(30, np.zeros(1)) == "" and aviso_de_offset(0, None) == ""


def _medir(stokes, retardo=90.0):
    """Simula las cuatro medidas del metodo estatico sobre un estado conocido."""
    return [intensidad_teorica(stokes, p.analizador, 0.0 if p.qwp == "fuera" else retardo)
            for p in pasos_estaticos(retardo)]


def test_la_inversion_recupera_cada_estado_de_referencia():
    for nombre, s in ESTADOS.items():
        recuperado = stokes_desde_intensidades(*_medir(s))
        assert np.allclose(recuperado, s, atol=1e-12), nombre


def test_los_pasos_siguen_el_orden_de_goldstein():
    """QWP fuera en las tres primeras; analizador a 0, 45, 90 y 45."""
    assert [p.analizador for p in PASOS_ESTATICO] == [0.0, 45.0, 90.0, 45.0]
    assert [p.qwp == "fuera" for p in PASOS_ESTATICO] == [True, True, True, False]


def test_intensidad_teorica_es_la_ley_de_malus_sin_retardador():
    """Con luz lineal horizontal y sin QWP, I(theta) = cos^2(theta)/1."""
    for grados in (0, 30, 45, 60, 90):
        i = intensidad_teorica((1, 1, 0, 0), grados, 0.0)
        assert np.isclose(i, np.cos(np.deg2rad(grados)) ** 2)


def test_grado_de_polarizacion_de_los_estados_puros_y_del_despolarizado():
    assert np.isclose(parametros(ESTADOS["lineal horizontal"])["DOP"], 1.0)
    assert np.isclose(parametros(ESTADOS["circular derecha"])["DOP"], 1.0)
    assert np.isclose(parametros(ESTADOS["sin polarizar"])["DOP"], 0.0)
    mezcla = (2, 1, 0, 0)                      # mitad polarizada
    assert np.isclose(parametros(mezcla)["DOP"], 0.5)


def test_azimut_y_elipticidad_de_los_estados_conocidos():
    p = parametros(ESTADOS["lineal horizontal"])
    assert np.isclose(p["azimut"], 0.0) and np.isclose(p["elipticidad"], 0.0)
    assert np.isclose(parametros(ESTADOS["lineal +45"])["azimut"], 45.0)
    assert np.isclose(parametros(ESTADOS["lineal vertical"])["azimut"], 90.0)
    # circular: elipticidad +-45 grados, y el signo da el sentido de giro
    assert np.isclose(parametros(ESTADOS["circular derecha"])["elipticidad"], 45.0)
    assert np.isclose(parametros(ESTADOS["circular izquierda"])["elipticidad"], -45.0)


def test_dolp_y_docp_separan_la_parte_lineal_de_la_circular():
    p = parametros(ESTADOS["lineal +45"])
    assert np.isclose(p["DOLP"], 1.0) and np.isclose(p["DOCP"], 0.0)
    p = parametros(ESTADOS["circular derecha"])
    assert np.isclose(p["DOLP"], 0.0) and np.isclose(p["DOCP"], 1.0)


def test_funciona_pixel_a_pixel_sobre_imagenes():
    """La misma cuenta sobre una imagen con dos mitades de distinta polarizacion."""
    alto, ancho = 4, 6
    s = np.zeros((4, alto, ancho))
    s[0] = 1.0
    s[1, :, :3] = 1.0          # mitad izquierda: lineal horizontal
    s[2, :, 3:] = 1.0          # mitad derecha: lineal a 45
    medidas = [intensidad_teorica(s, p.analizador,
                                  0.0 if p.qwp == "fuera" else 90.0)
               for p in PASOS_ESTATICO]
    p = parametros(stokes_desde_intensidades(*medidas))
    assert p["azimut"].shape == (alto, ancho)
    assert np.allclose(p["azimut"][:, :3], 0.0)
    assert np.allclose(p["azimut"][:, 3:], 45.0)
    assert np.allclose(p["DOLP"], 1.0)


def test_pixeles_sin_luz_no_generan_nan():
    """S0 = 0 daria 0/0; tiene que salir 0 y no contaminar la imagen."""
    p = parametros(np.zeros((4, 3, 3)))
    for clave in ("DOP", "DOLP", "DOCP", "azimut", "elipticidad"):
        assert np.isfinite(p[clave]).all(), clave


def test_falso_color_es_bgr_de_8_bits():
    s = np.zeros((4, 5, 7))
    s[0] = 100.0
    s[1] = 100.0                                # lineal horizontal, DOLP 1
    img = imagen_falso_color(parametros(s))
    assert img.shape == (5, 7, 3) and img.dtype == np.uint8


def _area_orientada(pts):
    """Area con signo (formula del zapatero): el signo da el sentido de giro."""
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))


def test_la_elipse_de_luz_lineal_es_un_segmento_en_su_azimut():
    pts = elipse_puntos(1, 0, 0)                  # lineal horizontal
    assert np.allclose(pts[:, 1], 0.0, atol=1e-12)     # todo sobre el eje x
    assert np.isclose(np.abs(pts[:, 0]).max(), 1.0)    # semieje = sqrt(Ipol)

    pts = elipse_puntos(0, 1, 0)                  # lineal a 45 grados
    assert np.allclose(pts[:, 1], pts[:, 0], atol=1e-12)   # sobre la recta y = x


def test_la_elipse_de_luz_circular_es_una_circunferencia():
    pts = elipse_puntos(0, 0, 1)
    radios = np.hypot(pts[:, 0], pts[:, 1])
    assert np.allclose(radios, radios[0])
    assert np.isclose(radios[0], np.sqrt(0.5))    # A = B = sqrt(Ipol/2)


def test_el_signo_de_s3_invierte_el_sentido_de_giro():
    derecha = _area_orientada(elipse_puntos(0, 0, 1))
    izquierda = _area_orientada(elipse_puntos(0, 0, -1))
    assert derecha > 0 > izquierda
    assert np.isclose(derecha, -izquierda)        # espejo exacto


def test_la_elipse_general_tiene_los_semiejes_de_la_elipticidad():
    s1, s2, s3 = 0.6, 0.0, 0.8                    # chi = asin(0.8)/2
    pts = elipse_puntos(s1, s2, s3)
    radios = np.hypot(pts[:, 0], pts[:, 1])
    ip = np.sqrt(s1 ** 2 + s2 ** 2 + s3 ** 2)
    chi = 0.5 * np.arcsin(s3 / ip)
    assert np.isclose(radios.max(), np.sqrt(ip) * np.cos(chi))
    assert np.isclose(radios.min(), np.sqrt(ip) * np.sin(abs(chi)))
    # los semiejes cumplen la relacion que los define
    assert np.isclose(radios.max() ** 2 + radios.min() ** 2, ip)


def test_elipse_de_luz_sin_polarizar_no_explota():
    assert np.allclose(elipse_puntos(0, 0, 0), 0.0)


def test_clasificar_reconoce_cada_estado_de_referencia():
    esperado = {"lineal horizontal": 2, "lineal +45": 3, "lineal vertical": 4,
                "lineal -45": 5, "circular derecha": 8, "circular izquierda": 9,
                "sin polarizar": 1}
    for nombre, s in ESTADOS.items():
        # como imagen de 1 pixel, que es como lo usa la GUI
        img = np.array([[float(c)] for c in s]).reshape(4, 1, 1)
        codigo = int(clasificar(parametros(img))[0, 0])
        assert codigo == esperado[nombre], f"{nombre}: dio {codigo}"


def test_clasificar_marca_como_sin_señal_lo_que_esta_en_el_piso():
    s = np.zeros((4, 1, 4))
    s[0] = [[100.0, 100.0, 1.0, 0.0]]     # los dos ultimos, muy por debajo
    s[1] = [[100.0, 100.0, 1.0, 0.0]]     # lineal horizontal donde hay luz
    codigo = clasificar(parametros(s))[0]
    assert list(codigo[:2]) == [2, 2]     # lineal H donde llego señal
    assert list(codigo[2:]) == [0, 0]     # sin señal donde no


def test_clasificar_separa_eliptica_de_circular_por_elipticidad():
    import math
    # chi = 22.5 grados: entre los dos umbrales, tiene que dar eliptica
    chi = math.radians(22.5)
    s = np.array([1.0, math.cos(2 * chi), 0.0, math.sin(2 * chi)]).reshape(4, 1, 1)
    assert int(clasificar(parametros(s))[0, 0]) == 6          # eliptica derecha
    s[3] *= -1
    assert int(clasificar(parametros(s))[0, 0]) == 7          # eliptica izquierda


def test_imagen_estados_usa_la_paleta_y_cubre_toda_la_imagen():
    s = np.zeros((4, 3, 2))
    s[0] = 100.0
    s[1] = 100.0
    img = imagen_estados(parametros(s))
    assert img.shape == (3, 2, 3) and img.dtype == np.uint8
    assert tuple(int(v) for v in img[0, 0]) == ESTADOS_CLASES[2][1]   # lineal H


def test_exportar_escribe_fotos_stokes_y_falso_color(tmp_path):
    s = np.zeros((4, 4, 4))
    s[0] = 200.0
    s[1] = 200.0
    medidas = {p.n: np.asarray(i, dtype=np.float64) for p, i in
               zip(PASOS_ESTATICO, [intensidad_teorica(s, p.analizador,
                                                       0.0 if p.qwp == "fuera" else 90.0)
                                    for p in PASOS_ESTATICO])}
    p = parametros(stokes_desde_intensidades(*[medidas[n] for n in (1, 2, 3, 4)]))
    escritos = exportar(tmp_path, medidas, p, ".png")

    nombres = [f.name for f in escritos]
    assert sum(n.startswith("medida") and n.endswith(".png") for n in nombres) == 4
    assert any(n.endswith("_stokes.npz") for n in nombres)
    assert any(n.endswith("_falsocolor.png") for n in nombres)
    guardado = np.load([f for f in escritos if f.suffix == ".npz"][0])
    assert np.allclose(guardado["S1"], 200.0)       # float64, sin cuantizar
    assert guardado["azimut"].dtype == np.float64


# --- metodo dinamico ---

def _tomas(stokes, angulos, retardo=RETARDO_QWP):
    """Simula las tomas del dinamico con el producto de Mueller, no con la formula."""
    return [fila_dinamica(t, retardo) @ np.asarray(stokes, dtype=np.float64) for t in angulos]


def test_el_dinamico_usa_la_misma_convencion_que_el_estatico():
    # El paso 4 del estatico armado con matrices de Mueller (lamina a 0, analizador
    # a 45) da lo mismo que la (6-6): el signo de S3 es el mismo en los dos metodos.
    for nombre, s in ESTADOS.items():
        s = np.array(s, dtype=np.float64)
        m = (mueller_polarizador(45.0) @ mueller_retardador(0.0, 90.0) @ s)[0]
        assert np.isclose(m, intensidad_teorica(s, 45.0, 90.0)), nombre
        for t in (0.0, 30.0, 90.0):          # sin lamina, Malus
            assert np.isclose((mueller_polarizador(t) @ s)[0], intensidad_teorica(s, t, 0.0))


def test_la_fila_dinamica_es_la_modulacion_de_goldstein():
    rng = np.random.default_rng(7)
    for _ in range(20):
        s = rng.normal(size=4)
        a, b, c, d = s[0] + s[1] / 2, s[3], s[1] / 2, s[2] / 2
        t = np.deg2rad(rng.uniform(0, 360))
        esperado = 0.5 * (a - b * np.sin(2 * t) + c * np.cos(4 * t) + d * np.sin(4 * t))
        assert np.isclose(fila_dinamica(np.rad2deg(t)) @ s, esperado)


def test_con_pasos_iguales_da_las_sumas_de_fourier_del_libro():
    for n, recorrido in ((16, 180.0), (36, 360.0)):
        ang = angulos_dinamicos(n, 0.0, recorrido)
        s = np.array([2.0, 0.3, -0.5, 0.8])
        i = np.array(_tomas(s, ang))
        t = np.deg2rad(ang)
        a = 2 / n * i.sum()
        b = -4 / n * (i * np.sin(2 * t)).sum()
        c = 4 / n * (i * np.cos(4 * t)).sum()
        d = 4 / n * (i * np.sin(4 * t)).sum()
        fourier = np.array([a - c, 2 * c, 2 * d, b])
        ajuste, _ = stokes_dinamico(i, ang)
        assert np.allclose(ajuste, fourier) and np.allclose(ajuste, s)


def test_el_dinamico_recupera_cada_estado_de_referencia():
    series = [(n, 360.0) for n in (5, 7, 9, 16, 36)] + [(n, 180.0) for n in (5, 8, 12)]
    for n, recorrido in series:
        for inicio in (0.0, 37.5, 350.0):
            ang = angulos_dinamicos(n, inicio, recorrido)
            for nombre, s in ESTADOS.items():
                got, residuo = stokes_dinamico(_tomas(s, ang), ang)
                assert np.allclose(got, s, atol=1e-9), (nombre, n, recorrido, inicio)
                assert residuo < 1e-9
                dop = parametros(got)["DOP"]
                assert np.isclose(dop, 0.0 if nombre == "sin polarizar" else 1.0, atol=1e-9)


def test_los_angulos_vuelven_a_contar_desde_cero_al_pasar_360():
    ang = angulos_dinamicos(8, 300.0, 360.0)
    assert np.allclose(ang[:3], [300.0, 345.0, 30.0])
    assert ((0 <= ang) & (ang < 360)).all()
    assert np.allclose(angulos_dinamicos(4, 0.0, 180.0), [0.0, 45.0, 90.0, 135.0])


def test_no_todo_numero_de_tomas_separa_los_cuatro_stokes():
    def sirve(n, r):
        return problema_de_tomas(angulos_dinamicos(n, 0.0, r)) == ""
    assert not any(sirve(n, 360.0) for n in (4, 6, 8))     # sin 4theta se anula o se pliega
    assert all(sirve(n, 360.0) for n in (5, 7, 9, 10, 16))
    assert not sirve(4, 180.0) and all(sirve(n, 180.0) for n in (5, 6, 8))
    assert tomas_validas_cercanas(8, 360.0) in (7, 9)
    assert tomas_validas_cercanas(4, 180.0) == 5
    import pytest
    with pytest.raises(ValueError):
        stokes_dinamico([1.0] * 8, angulos_dinamicos(8, 0.0, 360.0))


def test_un_retardo_mal_supuesto_sesga_los_stokes_sin_dejar_residuo():
    # Con otro retardo la modulacion tiene los mismos terminos (1, sin2t, cos4t,
    # sin4t), solo con otros pesos: el ajuste cierra perfecto y los Stokes salen
    # corridos. Por eso el retardo de la lamina hay que conocerlo; el residuo no avisa.
    s = np.array([1.0, 0.2, -0.4, 0.7])
    ang = angulos_dinamicos(16, 0.0, 360.0)
    medidas = _tomas(s, ang, retardo=80.0)
    bien, res_bien = stokes_dinamico(medidas, ang, 80.0)
    mal, res_mal = stokes_dinamico(medidas, ang, 90.0)
    assert np.allclose(bien, s) and res_bien < 1e-9
    assert not np.allclose(mal, s, atol=0.02) and res_mal < 1e-9


def test_el_residuo_crece_con_un_angulo_mal_puesto():
    s = np.array([1.0, 0.3, 0.5, 0.6])
    ang = angulos_dinamicos(16, 0.0, 360.0)
    residuos = []
    for error in (0.0, 2.0, 10.0):           # la lamina quedo corrida en una toma
        puestos = ang.copy()
        puestos[5] += error
        residuos.append(float(stokes_dinamico(_tomas(s, puestos), ang)[1]))
    assert residuos[0] < 1e-12 < residuos[1] < residuos[2]


def test_el_dinamico_funciona_pixel_a_pixel_y_sin_luz_no_da_nan():
    ang = angulos_dinamicos(9, 0.0, 360.0)
    s = np.zeros((4, 2, 3))
    s[:, 0, 0] = ESTADOS["circular derecha"]
    s[:, 1, 2] = ESTADOS["lineal +45"]
    imgs = [np.tensordot(fila_dinamica(t), s, axes=1) for t in ang]
    got, residuo = stokes_dinamico(imgs, ang)
    assert got.shape == (4, 2, 3) and np.allclose(got, s, atol=1e-9)
    assert not np.isnan(residuo).any() and not np.isnan(parametros(got)["DOP"]).any()


def test_los_pasos_dinamicos_dejan_el_polarizador_fijo():
    pasos = pasos_dinamicos(angulos_dinamicos(5, 350.0, 360.0))
    assert [p.n for p in pasos] == [1, 2, 3, 4, 5]
    assert all(p.analizador == 0.0 for p in pasos)
    assert "350.0" in pasos[0].qwp and "62.0" in pasos[1].qwp


def test_exportar_guarda_los_angulos_de_la_lamina(tmp_path):
    ang = angulos_dinamicos(5, 0.0, 360.0)
    medidas = {k + 1: np.full((2, 2), v) for k, v in enumerate(_tomas((1, 1, 0, 0), ang))}
    stokes, _ = stokes_dinamico([medidas[n] for n in sorted(medidas)], ang)
    escritos = exportar(tmp_path, medidas, parametros(stokes), ".npy",
                        {"angulo_qwp_deg": ang, "retardo_deg": np.float64(90.0)})
    guardado = np.load([f for f in escritos if f.suffix == ".npz"][0])
    assert np.allclose(guardado["angulo_qwp_deg"], ang) and guardado["retardo_deg"] == 90.0
    assert sum(f.name.startswith("medida") for f in escritos) == 5


def test_todos_los_formatos_de_foto_son_validos():
    """El combo de exportacion no debe ofrecer nada que save_frame_as rechace."""
    assert {".npy", ".tiff", ".png", ".jpg"} <= set(FORMATOS)


# --- tests de la calibracion ---------------------------------------------------

def _instrumento_real(angulos, retardo=84.0, desfase_lamina=3.0, polarizador=-2.0, ganancia=50.0):
    """W de un polarimetro imperfecto, armada con el producto de Mueller."""
    return ganancia * np.array([(mueller_polarizador(polarizador)
                                 @ mueller_retardador(t + desfase_lamina, retardo))[0]
                                for t in angulos])


ESTADOS_CAL = [stokes_de_lectura(a, e, d) for a, e, d in
               ((0, 0, 1), (90, 0, 1), (45, 0, 1), (135, 0, 1), (0, 45, 1), (0, -45, 1),
                (22, 20, 0.97))]


def _series(w, estados, potencias):
    return np.array([p * (w @ s) for p, s in zip(potencias, estados)])


def _aprox(x, tol=1e-6):
    import pytest
    return pytest.approx(x, abs=tol)


def test_la_matriz_nominal_del_estatico_es_la_inversion_cerrada():
    w = matriz_nominal("estatico")
    for nombre, s in ESTADOS.items():
        assert np.allclose(np.linalg.pinv(w) @ np.array(_medir(s)), s), nombre
    assert np.allclose(matriz_nominal("dinamico", [0, 30]), matriz_dinamica([0, 30]))


def test_la_lectura_del_polarimetro_pasa_a_stokes_en_ejes_de_la_camara():
    import pytest
    assert np.allclose(stokes_de_lectura(0, 0), ESTADOS["lineal horizontal"])
    assert np.allclose(stokes_de_lectura(45, 0), ESTADOS["lineal +45"])
    assert np.allclose(stokes_de_lectura(0, 45), ESTADOS["circular derecha"])
    assert np.allclose(stokes_de_lectura(0, 45, invertir_s3=True), ESTADOS["circular izquierda"])
    # Un polarimetro girado 5 grados lee 50 lo que para la camara esta a 45.
    assert np.allclose(stokes_de_lectura(50, 0, desfase_deg=5), ESTADOS["lineal +45"])
    assert np.allclose(stokes_de_lectura(30, 10, 0.5)[1:], 0.5 * stokes_de_lectura(30, 10)[1:])
    with pytest.raises(ValueError):
        stokes_de_lectura(0, 50)
    with pytest.raises(ValueError):
        stokes_de_lectura(0, 0, 1.5)


def test_la_convencion_de_s3_es_la_del_resto_del_programa():
    # Lo que dicen los pasos: P_gen a 0 y eje rapido a +45 da S3 > 0.
    s = mueller_retardador(45, 90) @ np.array(ESTADOS["lineal horizontal"], dtype=float)
    assert np.allclose(s, ESTADOS["circular derecha"])


def test_hacen_falta_estados_que_no_dejen_ambiguedad():
    h, v, p45, m45, r, l, _eli = ESTADOS_CAL
    assert "al menos" in problema_de_estados([h, v, p45, r])
    assert "no separan" in problema_de_estados([h, v, p45, m45, (1, 0.5, 0.5, 0)])
    # Los cuatro lineales viven en un plano: con un solo circular la escala de ese
    # plano se confunde con la potencia de cada estado.
    assert "potencia" in problema_de_estados([h, v, p45, m45, r])
    assert problema_de_estados([h, v, p45, m45, r, l]) == ""
    assert problema_de_estados(ESTADOS_CAL) == ""


def test_la_calibracion_recupera_el_instrumento_sin_conocer_las_potencias():
    ang = angulos_dinamicos(16)
    w_real = _instrumento_real(ang)
    potencias = np.array([1.0, 0.4, 2.2, 1.3, 0.8, 1.1, 0.6])
    w, a, residuo = ajustar_instrumento(_series(w_real, ESTADOS_CAL, potencias), ESTADOS_CAL)
    assert residuo < 1e-9
    escala = potencias.mean()        # la escala queda fijada con potencia media 1
    assert np.allclose(w, w_real * escala, rtol=1e-7, atol=1e-7)
    assert np.allclose(a, potencias / escala)


def test_la_calibracion_corrige_lo_que_el_modelo_ideal_sesga():
    ang = angulos_dinamicos(16)
    w_real = _instrumento_real(ang)
    w = ajustar_instrumento(_series(w_real, ESTADOS_CAL, np.ones(7)), ESTADOS_CAL)[0]
    nuevo = stokes_de_lectura(70, -12, 0.9)          # no se uso al calibrar
    i = 0.7 * (w_real @ nuevo)
    nominal = stokes_dinamico(i, ang)[0]
    calibrado = stokes_con_matriz(i, w)[0]
    assert error_en_esfera(nominal, nuevo) > 3.0
    assert error_en_esfera(calibrado, nuevo) < 1e-6
    assert float(parametros(calibrado)["DOP"]) == _aprox(0.9)


def test_la_calibracion_funciona_pixel_a_pixel():
    ang = angulos_dinamicos(9)
    w_real = _instrumento_real(ang)
    w = ajustar_instrumento(_series(w_real, ESTADOS_CAL, np.ones(7)), ESTADOS_CAL)[0]
    s = stokes_de_lectura(120, 30)
    luz = np.linspace(0, 2, 12).reshape(3, 4)        # incluye un pixel sin luz
    fotos = [fila * luz for fila in w_real @ s]
    stokes, residuo = stokes_con_matriz(fotos, w)
    assert stokes.shape == (4, 3, 4) and np.isfinite(residuo).all()
    assert np.allclose(stokes[:, 2, 3] / stokes[0, 2, 3], s)


def test_el_residuo_no_depende_de_la_escala_de_la_matriz():
    # Una W calibrada viene con su propia escala: el residuo tiene que ser el mismo.
    ang = angulos_dinamicos(16)
    w = matriz_dinamica(ang)
    i = w @ np.array([100.0, 30.0, -20.0, 50.0])
    i[3] += 2.0                                    # una toma que no cierra
    _s, res = stokes_con_matriz(i, w)
    _s, res_escalada = stokes_con_matriz(i, 37.0 * w)
    assert res > 0.001 and float(res_escalada) == _aprox(float(res), 1e-12)


def test_estima_el_retardo_real_y_los_desfases_de_los_ejes():
    ang = angulos_dinamicos(16)
    w = ajustar_instrumento(_series(_instrumento_real(ang, 84.0, 3.0, -2.0), ESTADOS_CAL,
                                    np.ones(7)), ESTADOS_CAL)[0]
    lam = parametros_de_lamina(w, ang)
    assert lam["retardo"] == _aprox(84.0, 0.01)
    assert lam["desfase_lamina"] == _aprox(3.0, 0.01)
    assert lam["desfase_polarizador"] == _aprox(-2.0, 0.01)
    assert lam["residuo_modelo"] < 1e-3


def test_avisa_si_el_eje_marcado_es_el_lento():
    ang = angulos_dinamicos(16)
    lam = parametros_de_lamina(_instrumento_real(ang, 90.0, 92.0, 0.0), ang)
    assert abs(lam["desfase_lamina"]) > 45
    cal = {"metodo": "dinamico", "angulos": list(ang), "estados": [], "fecha": "hoy",
           "matriz": _instrumento_real(ang).tolist(), "residuo": 0.0, "retardo_nominal": 90.0,
           "lamina": lam, "nombres": []}
    assert "lento" in texto_informe(cal, [])


def test_el_informe_compara_sin_y_con_calibracion_y_valida_cruzado():
    ang = angulos_dinamicos(9)
    rng = np.random.default_rng(3)
    i = _series(_instrumento_real(ang), ESTADOS_CAL, rng.uniform(0.5, 2, 7))
    i += rng.normal(0, 0.002, i.shape) * i.mean()
    cal = crear_calibracion("dinamico", ang, 90.0, i, ESTADOS_CAL,
                            [n for n, _ in ESTADOS_SUGERIDOS])
    nominal_w = matriz_nominal("dinamico", ang)
    filas = informe_calibracion(i, ESTADOS_CAL, cal["matriz"], nominal_w)
    nominal = np.mean([f["error_nominal"] for f in filas])
    assert np.mean([f["error_calibrado"] for f in filas]) < 1.0 < nominal
    assert np.mean([f["error_cruzado"] for f in filas]) < nominal / 3
    # Con seis estados, quitar uno deja la ambiguedad: no hay validacion cruzada.
    seis = informe_calibracion(i[:6], ESTADOS_CAL[:6], cal["matriz"], nominal_w)
    assert all(np.isnan(f["error_cruzado"]) for f in seis)
    texto = texto_informe(cal, filas)
    assert "retardo real" in texto and "validacion cruzada" in texto and "eliptico" in texto


def test_el_estatico_tambien_se_calibra():
    w_real = 30 * np.array([(mueller_polarizador(p.analizador + 1.5)
                             @ (np.eye(4) if p.qwp == "fuera" else mueller_retardador(2, 80)))[0]
                            for p in PASOS_ESTATICO])
    w = ajustar_instrumento(_series(w_real, ESTADOS_CAL, np.ones(7)), ESTADOS_CAL)[0]
    nuevo = stokes_de_lectura(10, 25)
    assert error_en_esfera(stokes_desde_intensidades(*(w_real @ nuevo)), nuevo) > 1
    assert error_en_esfera(stokes_con_matriz(w_real @ nuevo, w)[0], nuevo) < 1e-6


# --- retardo arbitrario --------------------------------------------------------

RETARDOS_DE_PRUEBA = (20.0, 37.0, 60.0, 85.0, 90.0, 100.0, 120.0, 150.0, 200.0, 270.0, -45.0, 450.0)


def test_el_estatico_recupera_cada_estado_con_cualquier_retardo():
    # La cuarta medida se simula con intensidad_teorica (Goldstein 6-6), no con la
    # formula que se invierte.
    for d in RETARDOS_DE_PRUEBA:
        for nombre, s in ESTADOS.items():
            recuperado = stokes_desde_intensidades(*_medir(s, d), retardo_deg=d)
            assert np.allclose(recuperado, s, atol=1e-9), (d, nombre)


def test_el_estatico_con_90_grados_es_la_forma_de_goldstein():
    i = _medir(ESTADOS["circular derecha"])
    assert np.allclose(stokes_desde_intensidades(*i), stokes_desde_intensidades(*i, retardo_deg=90.0))
    s = stokes_desde_intensidades(*i)
    assert s[3] == _aprox(2 * i[3] - (i[0] + i[2]), 1e-12)


def test_ignorar_el_retardo_sesga_s3_en_s2_cos_d_sobre_sen_d():
    # Una lamina de 80 grados leida como cuarto de onda: la luz lineal a +45 muestra
    # una S3 falsa, y la correccion la devuelve a cero.
    d = 80.0
    s = np.array(ESTADOS["lineal +45"], dtype=float)
    i = _medir(s, d)
    ingenuo = stokes_desde_intensidades(*i)
    assert abs(ingenuo[3]) > 0.1 and ingenuo[3] == _aprox(np.cos(np.deg2rad(d)), 1e-9)
    assert stokes_desde_intensidades(*i, retardo_deg=d)[3] == _aprox(0.0, 1e-12)


def test_el_estatico_se_rechaza_con_media_onda_y_onda_completa():
    import pytest
    i = _medir(ESTADOS["lineal horizontal"])
    for d in (0.0, 180.0, 360.0, -180.0):
        with pytest.raises(ValueError, match="S3"):
            stokes_desde_intensidades(*i, retardo_deg=d)


def test_con_tres_medidas_la_parte_lineal_no_inventa_circular_con_otro_retardo():
    for d in (60.0, 90.0, 130.0):
        for nombre in ("lineal +45", "lineal horizontal", "lineal vertical"):
            s = ESTADOS[nombre]
            i1, i2, i3, _i4 = _medir(s, d)
            i4 = cuarta_medida_sin_circular(i1, i2, i3, d)
            assert stokes_desde_intensidades(i1, i2, i3, i4, d)[3] == _aprox(0.0, 1e-12), (d, nombre)


def test_los_pasos_estaticos_dicen_la_formula_del_retardo():
    assert pasos_estaticos(90.0)[3].formula == "I4 = (S0 + S3)/2" == PASOS_ESTATICO[3].formula
    f = pasos_estaticos(60.0)[3].formula
    assert "0.5000 S2" in f and "0.8660 S3" in f
    assert [p.analizador for p in pasos_estaticos(60.0)] == [0.0, 45.0, 90.0, 45.0]


def test_el_dinamico_recupera_cada_estado_con_cualquier_retardo():
    # Las tomas salen del producto de Mueller polarizador x retardador, no de la formula.
    for d in RETARDOS_DE_PRUEBA:
        if problema_de_retardo(d, "dinamico"):
            continue
        for n in (9, 16):
            ang = angulos_dinamicos(n)
            for nombre, s in ESTADOS.items():
                stokes, res = stokes_dinamico(_tomas(s, ang, d), ang, d)
                assert np.allclose(stokes, s, atol=1e-9), (d, n, nombre)
                assert float(res) < 1e-9


def test_el_retardo_solo_cuenta_modulo_360():
    ang = angulos_dinamicos(9)
    assert np.allclose(matriz_dinamica(ang, 70.0), matriz_dinamica(ang, 430.0))
    assert np.allclose(matriz_estatica(70.0), matriz_estatica(-290.0))
    s = ESTADOS["circular derecha"]
    # delta y 360 - delta difieren solo en el signo de S3: eje rapido contra lento.
    a = stokes_dinamico(_tomas(s, ang, 250.0), ang, 250.0)[0]
    b = stokes_dinamico(_tomas(s, ang, 250.0), ang, 110.0)[0]
    assert np.allclose(a, s) and b[3] < 0


def test_el_dinamico_rechaza_el_retardo_que_no_se_puede_invertir():
    import pytest
    ang = angulos_dinamicos(16)
    for d in (0.0, 180.0, 360.0):
        assert "S3" in problema_de_tomas(ang, d)
        with pytest.raises(ValueError, match="S3"):
            stokes_dinamico(np.ones(16), ang, d)
    assert problema_de_tomas(ang, 85.0) == ""


def test_las_amplificaciones_del_ruido_son_las_que_dicen_las_formulas():
    # Se mide en la matriz: la norma de cada fila de la pseudoinversa es cuanto ruido
    # blanco de las tomas llega a cada Stokes.
    ang = angulos_dinamicos(16)
    base = np.linalg.norm(np.linalg.pinv(matriz_dinamica(ang, 90.0)), axis=1)
    for d in (30.0, 45.0, 60.0, 75.0, 120.0, 150.0, 200.0, 250.0):
        medido = np.linalg.norm(np.linalg.pinv(matriz_dinamica(ang, d)), axis=1) / base
        a3, a12, a0 = amplificaciones_de_retardo(d)
        assert medido[3] == _aprox(a3, 1e-9), d
        assert medido[1] == _aprox(a12, 1e-9) and medido[2] == _aprox(a12, 1e-9), d
        assert medido[0] == _aprox(a0, 1e-9), d
    assert np.allclose(amplificaciones_de_retardo(90.0), (1.0, 1.0, 1.0), atol=1e-12)
    assert amplificaciones_de_retardo(180.0)[0] == float("inf")
    assert amplificaciones_de_retardo(0.0) == (float("inf"), float("inf"), float("inf"))


def test_la_amplificacion_de_s3_en_el_estatico_incluye_el_ruido_de_las_otras_fotos():
    base = np.linalg.norm(np.linalg.pinv(matriz_estatica(90.0)), axis=1)
    for d in (30.0, 45.0, 60.0, 120.0, 135.0, 150.0, 200.0, 300.0):
        medido = np.linalg.norm(np.linalg.pinv(matriz_estatica(d)), axis=1) / base
        a3, a12, a0 = amplificaciones_de_retardo(d, "estatico")
        assert medido[3] == _aprox(a3, 1e-9), d
        assert np.allclose(medido[:3], 1.0, atol=1e-12) and a12 == a0 == 1.0, d


def test_los_rangos_de_retardo_son_exactamente_donde_no_hay_aviso():
    for metodo, esperado in (("estatico", ((32.42, 135.30), (224.70, 327.58))),
                             ("dinamico", ((66.29, 150), (210, 293.71)))):
        rangos = rangos_de_retardo(metodo)
        assert np.allclose(rangos, esperado, atol=0.01), metodo
        for d in np.arange(0.5, 360.0, 1.0):
            dentro = any(lo - 1e-9 <= d <= hi + 1e-9 for lo, hi in rangos)
            assert (aviso_de_retardo(d, metodo) == "") == dentro, (metodo, d)


def test_el_aviso_dice_que_se_pierde_y_donde_sirve():
    assert aviso_de_retardo(90.0, "dinamico") == "" == aviso_de_retardo(90.0, "estatico")
    a = aviso_de_retardo(45.0, "dinamico")
    assert "S1 y S2" in a and "S0" in a and "66 a 150" in a and "S3" not in a
    a = aviso_de_retardo(20.0, "estatico")
    assert "S3" in a and "32 a 135" in a and "S1" not in a
    assert "casi inservible" in aviso_de_retardo(5.0, "dinamico")
    assert "casi inservible" in aviso_de_retardo(177.0, "estatico")
    # El estatico no pierde nada a 45 grados por S1 y S2: solo S3, y todavia a 1.4.
    assert aviso_de_retardo(45.0, "estatico") == ""
    # Por encima de 90 el ruido de S3 crece mas rapido (arrastra el de las otras fotos).
    assert aviso_de_retardo(140.0, "estatico") != "" and aviso_de_retardo(40.0, "estatico") == ""
    # Los bordes exactos no avisan aunque sin(30) salga 0.5000000000000001 en coma flotante.
    assert aviso_de_retardo(32.4214871761, "estatico") == ""
    assert aviso_de_retardo(150.0, "dinamico") == "" and aviso_de_retardo(210.0, "dinamico") == ""
    assert aviso_de_retardo(170.0, "dinamico") != ""


def test_el_problema_de_retardo_es_solo_lo_que_no_se_puede_invertir():
    for d in (0.0, 180.0, 360.0, -180.0, 720.0):
        assert "S3" in problema_de_retardo(d), d
    assert "onda completa" in problema_de_retardo(0.0)
    assert "media onda" in problema_de_retardo(180.0)
    for d in (1.0, 5.0, 45.0, 90.0, 179.0, 270.0):
        assert problema_de_retardo(d) == "", d
    assert problema_de_retardo(float("nan")) != ""
    assert aviso_de_retardo(180.0) == ""         # ya lo dice problema_de_retardo


def test_la_matriz_nominal_del_estatico_sigue_al_retardo():
    for d in (50.0, 90.0, 140.0):
        w = matriz_nominal("estatico", retardo_deg=d)
        for nombre, s in ESTADOS.items():
            assert np.allclose(w @ np.asarray(s, dtype=float), _medir(s, d)), (d, nombre)
            assert np.allclose(np.linalg.pinv(w) @ np.array(_medir(s, d)), s), (d, nombre)


def test_la_calibracion_estatica_estima_el_retardo_real_de_la_lamina():
    for real in (70.0, 85.0, 90.0, 130.0, 200.0):
        w_real = 30 * matriz_estatica(real)
        w = ajustar_instrumento(_series(w_real, ESTADOS_CAL, np.ones(7)), ESTADOS_CAL)[0]
        lam = retardo_de_estatico(w)
        esperado = (real + 180.0) % 360.0 - 180.0         # en (-180, 180]
        assert lam["retardo"] == _aprox(esperado, 1e-6), real
        assert lam["residuo_modelo"] < 1e-9
        cal = crear_calibracion("estatico", None, 90.0, _series(w_real, ESTADOS_CAL, np.ones(7)),
                                ESTADOS_CAL)
        assert cal["lamina"]["retardo"] == _aprox(esperado, 1e-6)


def test_la_calibracion_corrige_el_estatico_aunque_el_retardo_nominal_este_mal():
    real, nominal = 80.0, 90.0
    w_real = 30 * matriz_estatica(real)
    w = ajustar_instrumento(_series(w_real, ESTADOS_CAL, np.ones(7)), ESTADOS_CAL)[0]
    nuevo = stokes_de_lectura(30, 20, 0.9)
    i = w_real @ nuevo
    assert error_en_esfera(stokes_desde_intensidades(*i, retardo_deg=nominal), nuevo) > 1.0
    assert error_en_esfera(stokes_desde_intensidades(*i, retardo_deg=real), nuevo) < 1e-6
    assert error_en_esfera(stokes_con_matriz(i, w)[0], nuevo) < 1e-6


def test_la_calibracion_dinamica_acepta_retardos_mayores_a_180():
    # delta > 180 equivale a 360 - delta con el eje marcado como lento (+-90).
    ang = angulos_dinamicos(16)
    for real in (110.0, 250.0, 300.0):
        w = ajustar_instrumento(_series(_instrumento_real(ang, real, 2.0, 0.0), ESTADOS_CAL,
                                        np.ones(7)), ESTADOS_CAL)[0]
        lam = parametros_de_lamina(w, ang)
        assert lam["retardo"] == _aprox(real if real <= 180 else 360.0 - real, 0.01)
        assert lam["residuo_modelo"] < 1e-3
        assert abs(lam["desfase_lamina"]) > 45 if real > 180 else abs(lam["desfase_lamina"]) < 5


def test_el_informe_avisa_si_el_retardo_real_cae_donde_el_metodo_no_sirve():
    ang = angulos_dinamicos(16)
    i = _series(_instrumento_real(ang, 40.0, 0.0, 0.0), ESTADOS_CAL, np.ones(7))
    cal = crear_calibracion("dinamico", ang, 90.0, i, ESTADOS_CAL)
    assert "AVISO sobre el retardo real" in texto_informe(cal, [])
    bueno = crear_calibracion("dinamico", ang, 90.0, _series(_instrumento_real(ang, 90.0, 0, 0),
                                                              ESTADOS_CAL, np.ones(7)), ESTADOS_CAL)
    assert "AVISO sobre el retardo real" not in texto_informe(bueno, [])


def test_un_retardo_nominal_mayor_que_180_no_da_falso_aviso_de_eje_lento():
    ang = angulos_dinamicos(16)
    for nominal in (270.0, 250.0):
        i = _series(_instrumento_real(ang, nominal, 0.0, 0.0), ESTADOS_CAL, np.ones(7))
        cal = crear_calibracion("dinamico", ang, nominal, i, ESTADOS_CAL)
        assert not eje_lento(cal["lamina"], nominal)
        assert "parece ser el lento" not in texto_informe(cal, [])
        # La misma lamina declarada como rapida (90) si es el eje lento: ahi si avisa.
        assert eje_lento(cal["lamina"], 90.0)
    w = 30 * matriz_estatica(270.0)
    est = {"retardo": retardo_de_estatico(w)["retardo"]}
    assert est["retardo"] == _aprox(-90.0, 1e-6)
    assert not eje_lento(est, 270.0) and eje_lento(est, 90.0) and not eje_lento({"retardo": 80.0}, 90.0)


def test_el_informe_de_la_calibracion_estatica_trae_el_retardo():
    w_real = 30 * matriz_estatica(75.0)
    i = _series(w_real, ESTADOS_CAL, np.ones(7))
    cal = crear_calibracion("estatico", None, 75.0, i, ESTADOS_CAL, [n for n, _ in ESTADOS_SUGERIDOS])
    texto = texto_informe(cal, informe_calibracion(i, ESTADOS_CAL, cal["matriz"],
                                                   matriz_nominal("estatico", None, 75.0)))
    assert "retardo real de la lamina" in texto and "75.00" in texto and "desfase" not in texto


# --- esfera de Poincare --------------------------------------------------------

def _haz_gaussiano(alto=120, ancho=160, sx=30.0, sy=25.0):
    yy, xx = np.mgrid[0:alto, 0:ancho]
    return np.exp(-(((xx - ancho / 2) / sx) ** 2 + ((yy - alto / 2) / sy) ** 2))


def _mapas_con_ruido(estado, sigma=1.5, fondo=0.0, haz=None, semilla=0):
    """Las cuatro medidas del estatico de un haz gaussiano con ruido gaussiano en cada foto,
    ya invertidas a mapas de Stokes: lo mismo que ve el programa."""
    rng = np.random.default_rng(semilla)
    haz = _haz_gaussiano() if haz is None else haz
    estado = np.asarray(estado, dtype=float)
    s = estado[:, None, None] * 200.0 * haz if estado.ndim == 1 else estado * 200.0 * haz
    fotos = [intensidad_teorica(s, p.analizador, 0.0 if p.qwp == "fuera" else 90.0)
             + fondo + rng.normal(0.0, sigma, haz.shape) for p in PASOS_ESTATICO]
    stokes = stokes_desde_intensidades(*fotos)
    stokes[0] -= 2.0 * fondo                # el dark que restaria el programa
    return parametros(stokes), haz


def test_la_mascara_del_haz_deja_el_fondo_fuera_y_no_la_mueven_pixeles_calientes():
    p, haz = _mapas_con_ruido([1.0, 0.5, 0.3, 0.6], sigma=2.0, fondo=8.0)
    s0 = p["S0"].copy()
    s0[3, 5] += 5000.0                      # un pixel caliente lejos del haz
    s0[100:103, 10:13] += 400.0             # una mota brillante separada del haz
    m = mascara_del_haz(s0)
    verdad = haz >= FRACCION_HAZ_ESFERA
    assert not m[3, 5] and not m[101, 11]
    assert abs(int(m.sum()) - int(verdad.sum())) < 0.05 * verdad.sum()
    assert m[haz > 0.5].all() and not m[haz < 0.02].any()
    assert not mascara_del_haz(np.zeros((20, 20))).any()


def test_el_estado_promedio_recupera_el_estado_y_no_se_diluye_con_el_fondo():
    verdad = np.array([1.0, 0.5, 0.3, 0.6])
    verdad[1:] *= 0.95 / np.linalg.norm(verdad[1:])
    p, _haz = _mapas_con_ruido(verdad, sigma=2.0, fondo=8.0)
    m = mascara_del_haz(p["S0"])
    prom = estado_promedio(p, m)
    assert [prom["S1n"], prom["S2n"], prom["S3n"]] == [_aprox(v, 0.01) for v in verdad[1:]]
    assert prom["DOP"] == _aprox(0.95, 0.01) and prom["dispersion_deg"] < 8.0
    # Promediar todos los pixeles, fondo incluido, deja el promedio sin sentido: el
    # estado de cada pixel del fondo es ruido puro.
    ingenuo = np.array([np.nanmean(p[k] / np.where(p["S0"] == 0, np.nan, p["S0"]))
                        for k in ("S1", "S2", "S3")])
    assert np.abs(ingenuo - verdad[1:]).max() > 0.3
    assert 0.1 < prom["fraccion_imagen"] < 0.3


def test_el_promedio_separa_variacion_espacial_de_despolarizacion():
    # Mitad del haz horizontal, mitad vertical: cada pixel esta totalmente polarizado
    # pero el promedio de todo el haz no lo esta, y la dispersion lo dice.
    haz = _haz_gaussiano(sx=40.0, sy=40.0)
    s = np.zeros((4, *haz.shape))
    s[0] = 1.0
    s[1, :, :80], s[1, :, 80:] = 1.0, -1.0
    p, _ = _mapas_con_ruido(s / 1.0 * 1.0, sigma=0.5, haz=haz)
    prom = estado_promedio(p, mascara_del_haz(p["S0"]))
    assert prom["DOP"] < 0.15 and prom["DOP_pixeles"] > 0.9       # cada pixel polarizado, el promedio no
    assert np.isnan(prom["dispersion_deg"])                      # sin direccion media no hay dispersion
    pts = puntos_en_esfera(p, mascara_del_haz(p["S0"]))
    assert (pts[:, 0] > 0.8).sum() > 0.3 * len(pts) and (pts[:, 0] < -0.8).sum() > 0.3 * len(pts)


def test_la_dispersion_de_la_nube_crece_con_el_ruido():
    verdad = [1.0, 0.0, 0.0, 0.9]
    disp = []
    for sigma in (0.5, 2.0, 6.0):
        p, _ = _mapas_con_ruido(verdad, sigma=sigma, fondo=4.0, semilla=3)
        disp.append(estado_promedio(p, mascara_del_haz(p["S0"]))["dispersion_deg"])
    assert disp[0] < disp[1] < disp[2] and disp[0] < 3.0 and disp[2] > 4.0


def test_los_puntos_de_la_esfera_se_submuestrean_y_no_se_fuerzan_a_la_superficie():
    p, _ = _mapas_con_ruido([1.0, 0.0, 0.0, 0.8], sigma=3.0, fondo=4.0)
    m = mascara_del_haz(p["S0"])
    todos = puntos_en_esfera(p, m, max_puntos=10 ** 9)
    pocos = puntos_en_esfera(p, m, max_puntos=500)
    assert len(todos) == int(m.sum()) and pocos.shape == (500, 3)
    assert np.array_equal(pocos, puntos_en_esfera(p, m, max_puntos=500))     # semilla fija
    # Un pixel con mucho ruido puede quedar adentro (despolarizado) o afuera (DOP > 1):
    # los puntos se dibujan donde se midieron.
    norma = np.linalg.norm(todos, axis=1)
    assert norma.min() < 0.9 and norma.max() > 1.0


def test_el_estado_promedio_sin_haz_se_rechaza():
    import pytest
    p, _ = _mapas_con_ruido([1.0, 1.0, 0.0, 0.0])
    with pytest.raises(ValueError, match="no hay haz"):
        estado_promedio(p, np.zeros(p["S0"].shape, dtype=bool))


def test_la_proyeccion_de_la_esfera_pone_cada_polo_donde_dice_el_nombre():
    h, v, r, l = (np.array(x, dtype=float) for x in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)))
    giro = _rotar_esfera(np.stack([h, v, r, l]), 0.0, 0.0)
    assert giro[0, 0] == _aprox(1.0) and giro[1, 0] == _aprox(-1.0)       # H a la derecha, V a la izquierda
    assert giro[2, 2] == _aprox(1.0) and giro[3, 2] == _aprox(-1.0)       # R arriba, L abajo
    for az, el in ((30, 20), (-120, 75), (200, -40)):
        pts = np.random.default_rng(0).normal(size=(50, 3))
        assert np.allclose(np.linalg.norm(_rotar_esfera(pts, az, el), axis=1),
                           np.linalg.norm(pts, axis=1))


def test_la_vista_de_la_esfera_dibuja_el_promedio_y_la_nube():
    import pytest
    p, _ = _mapas_con_ruido([1.0, 0.6, 0.3, 0.6], sigma=1.5)
    m = mascara_del_haz(p["S0"])
    prom, pts = estado_promedio(p, m), puntos_en_esfera(p, m)
    vacia = vista_poincare(np.zeros((0, 3)), None, "pixeles", tam=300)
    nube = vista_poincare(pts, prom, "pixeles", tam=300)
    punto = vista_poincare(pts, prom, "promedio", tam=300)
    for img in (vacia, nube, punto):
        assert img.shape == (300, 300, 3) and img.dtype == np.uint8
    assert np.abs(nube.astype(int) - vacia.astype(int)).sum() > 0
    assert not np.array_equal(nube, punto)
    # La nube no se ve en modo promedio: ahi solo esta el punto.
    assert np.abs(punto.astype(int) - vacia.astype(int)).sum() < np.abs(
        nube.astype(int) - vacia.astype(int)).sum()
    # El punto del promedio cae donde lo proyecta la vista: marcado en magenta.
    az, el, tam = -35.0, 20.0, 300
    r = _rotar_esfera(np.array([prom["S1n"], prom["S2n"], prom["S3n"]]), az, el)
    px, py = int(round(tam / 2 + tam * 0.36 * r[0])), int(round(tam / 2 - tam * 0.36 * r[2]))
    magenta = np.array(_hex_bgr(CYBER["neon2"]))
    assert np.abs(punto[py, px].astype(int) - magenta).max() <= 3
    # Girar la vista cambia la imagen.
    assert not np.array_equal(vista_poincare(pts, prom, "pixeles", 10.0, 20.0, 300), nube)
    with pytest.raises(ValueError):
        vista_poincare(pts, prom, "otro")


def test_el_zoom_y_el_desplazamiento_mueven_la_proyeccion_como_se_espera():
    h = np.array([1.0, 0.0, 0.0])
    x1, y1, _ = proyectar_esfera(h, 0.0, 0.0, 400)
    x2, y2, _ = proyectar_esfera(h, 0.0, 0.0, 400, zoom=2.0)
    assert (x1 - 200) * 2 == _aprox(x2 - 200) and y1 == y2 == _aprox(200.0)       # el zoom agranda desde el centro
    x3, y3, _ = proyectar_esfera(h, 0.0, 0.0, 400, desplazamiento=(0.1, -0.05))
    assert x3 == _aprox(x1 + 40.0) and y3 == _aprox(y1 - 20.0)
    # Sin zoom ni desplazamiento es la vista de siempre: H a la derecha, R arriba.
    assert x1 > 200 and proyectar_esfera(np.array([0.0, 0.0, 1.0]), 0.0, 0.0, 400)[1] < 200


def test_acercar_con_la_rueda_no_mueve_lo_que_esta_bajo_el_cursor():
    punto3d = np.array([0.5, 0.3, 0.8]) / np.linalg.norm([0.5, 0.3, 0.8])
    zoom, pan = 1.0, (0.02, -0.03)
    for factor in (1.2, 1.2, 0.7, 2.0):
        x, y, _ = proyectar_esfera(punto3d, -35.0, 20.0, 400, zoom, pan)
        cursor = (x / 400 - 0.5, y / 400 - 0.5)
        zoom, pan = acercar_vista(zoom, pan, cursor, factor)
        x2, y2, _ = proyectar_esfera(punto3d, -35.0, 20.0, 400, zoom, pan)
        assert (x2, y2) == (_aprox(x, 1e-9), _aprox(y, 1e-9))
    # El zoom tiene limites: ni se pierde la esfera ni se pasa de ampliacion.
    assert acercar_vista(1.0, (0, 0), (0, 0), 1e6)[0] == ZOOM_ESFERA[1]
    assert acercar_vista(1.0, (0, 0), (0, 0), 1e-6)[0] == ZOOM_ESFERA[0]


def test_con_zoom_lo_que_queda_fuera_del_cuadro_no_se_acumula_en_el_borde():
    # Una nube lejos del centro, con zoom 6, cae toda fuera del cuadro: la imagen es la de
    # la esfera sin nube. Si los puntos se recortaran al borde, quedaria una linea brillante.
    nube = np.random.default_rng(0).normal([0.9, 0.0, 0.0], 0.02, (2000, 3))
    kw = dict(azimut_deg=0.0, elevacion_deg=0.0, tam=300, zoom=6.0)
    sin = vista_poincare(np.zeros((0, 3)), None, "pixeles", **kw)
    afuera = vista_poincare(nube, None, "pixeles", **kw)
    assert np.array_equal(afuera, sin)
    # Y con el mismo zoom pero la nube al centro de la vista, la nube si se ve.
    centro = np.random.default_rng(0).normal([0.0, -0.9, 0.0], 0.02, (2000, 3))
    kw["azimut_deg"], kw["elevacion_deg"] = 0.0, 0.0
    adentro = vista_poincare(centro, None, "pixeles", **kw)
    assert np.abs(adentro.astype(int) - sin.astype(int)).sum() > 0


def test_con_zoom_la_nube_ocupa_mas_pixeles_de_la_imagen():
    p, _ = _mapas_con_ruido([1.0, 0.6, 0.3, 0.6], sigma=1.5)
    pts = puntos_en_esfera(p, mascara_del_haz(p["S0"]))
    cambiados = []
    for zoom in (1.0, 2.5):
        m = np.array([0.6, 0.3, 0.6]); m = m / np.linalg.norm(m)
        _x, _y, _p = proyectar_esfera(m, -35.0, 20.0, 300, zoom)
        pan = (0.5 - _x / 300.0, 0.5 - _y / 300.0)           # la nube al centro del cuadro
        img = vista_poincare(pts, None, "pixeles", tam=300, zoom=zoom, desplazamiento=pan)
        sin = vista_poincare(np.zeros((0, 3)), None, "pixeles", tam=300, zoom=zoom, desplazamiento=pan)
        cambiados.append(int((np.abs(img.astype(int) - sin.astype(int)).sum(axis=2) > 20).sum()))
    assert cambiados[1] > 2 * cambiados[0] > 0


def test_el_texto_de_la_esfera_dice_el_estado_y_la_dispersion():
    p, _ = _mapas_con_ruido([1.0, 0.0, 0.0, 0.9], sigma=1.0)
    prom = estado_promedio(p, mascara_del_haz(p["S0"]))
    assert "DOP del promedio" in texto_esfera(prom, 100, "promedio")
    assert "dispersion" not in texto_esfera(prom, 100, "promedio")
    assert "dispersion" in texto_esfera(prom, 100, "pixeles") and "100 puntos" in texto_esfera(prom, 100, "pixeles")
    assert "DOP medio por pixel" in texto_esfera(prom, 100, "pixeles")
    prom_bajo = dict(prom, dispersion_deg=float("nan"))
    assert "n/d" in texto_esfera(prom_bajo, 100, "pixeles")
    assert "sin haz" in texto_esfera(None, 0, "pixeles")


def test_repetir_el_estado_anterior_saca_el_ultimo_y_devuelve_su_lectura():
    ses = {"estados": [np.array([1.0, 1, 0, 0]), np.array([1.0, -1, 0, 0])],
           "intensidades": [np.ones(4), 2 * np.ones(4)], "nombres": ["H", "V"],
           "lecturas": [(0.0, 0.0, 1.0), (90.0, 2.0, 0.98)], "calculada": True}
    assert quitar_ultimo_estado(ses) == (90.0, 2.0, 0.98)
    assert ses["nombres"] == ["H"] and len(ses["estados"]) == len(ses["intensidades"]) == 1
    assert ses["lecturas"] == [(0.0, 0.0, 1.0)] and ses["calculada"] is False
    assert quitar_ultimo_estado(ses) == (0.0, 0.0, 1.0)
    assert quitar_ultimo_estado(ses) is None and ses["estados"] == []
    # Una sesion vieja, sin lecturas guardadas, tambien se puede retroceder.
    vieja = {"estados": [np.ones(4)], "intensidades": [np.ones(4)], "nombres": ["H"]}
    assert quitar_ultimo_estado(vieja) is None and vieja["estados"] == []


def test_la_intensidad_del_haz_promedia_solo_el_haz_y_avisa_saturacion():
    import pytest
    fondo = np.zeros((20, 20))
    haz = fondo.copy()
    haz[5:10, 5:10] = 1.0
    medias, aviso = intensidades_del_haz([100 * haz + 2, 50 * haz + 2])
    assert np.allclose(medias, [102, 52]) and aviso == ""
    _m, aviso = intensidades_del_haz([255 * haz, 100 * haz])
    assert "saturado" in aviso
    with pytest.raises(ValueError):
        intensidades_del_haz([fondo, fondo])


def test_la_calibracion_se_guarda_y_solo_aplica_a_la_misma_serie(tmp_path):
    ang = angulos_dinamicos(9)
    i = _series(_instrumento_real(ang), ESTADOS_CAL, np.ones(7))
    cal = crear_calibracion("dinamico", ang, 90.0, i, ESTADOS_CAL, camara="IDS C1280R12C")
    leida = cargar_calibracion(guardar_calibracion(cal, tmp_path / "cal.json"))
    assert np.allclose(leida["matriz"], cal["matriz"])
    assert leida["lamina"]["retardo"] == _aprox(84.0, 0.01)
    assert calibracion_aplica(leida, "dinamico", angulos_dinamicos(9))
    assert not calibracion_aplica(leida, "dinamico", angulos_dinamicos(16))
    assert not calibracion_aplica(leida, "dinamico", angulos_dinamicos(9, 10.0))
    assert not calibracion_aplica(leida, "estatico")
    assert not calibracion_aplica(None, "estatico")
    (tmp_path / "mala.json").write_text("{no es json", encoding="utf-8")
    assert cargar_calibracion(tmp_path / "mala.json") is None
    assert cargar_calibracion(tmp_path / "no_existe.json") is None
    assert "9 tomas" in describir_calibracion(leida)



def test_cada_montaje_tiene_su_esquema_con_la_lamina_antes_del_polarizador():
    import pytest
    for montaje in MONTAJES:
        esq = elementos_esquema(montaje)
        nombres = [e[0] for e in esq["elementos"]]
        assert nombres[-1] == "CAMARA"
        # Goldstein: la lamina del polarimetro va antes de su polarizador.
        assert nombres[-3] == "QWP" and nombres[-2] in ("P", "ANALIZADOR"), montaje
        assert (esq["referencia"] is not None) == montaje.startswith("calibracion")
        assert (esq["gira"] is not None) == montaje.endswith("dinamico")
        if esq["gira"] is not None:
            assert nombres[esq["gira"]] == "QWP"
    assert elementos_esquema("calibracion-dinamico")["elementos"][4][2] == "ref"
    with pytest.raises(ValueError):
        elementos_esquema("otro")


if __name__ == "__main__":
    raise SystemExit(main())
