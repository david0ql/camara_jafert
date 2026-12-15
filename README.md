# camara-jafert

Dos programas para Windows que trabajan con cámaras **Thorlabs DCx** e **IDS uEye**.
Se probaron con una Thorlabs DCU224C (1280x1024, CCD color, píxel de 4.65 µm) y con una
IDS uEye C1280R12C (1280x1024, CMOS color, píxel de 5.20 µm). Los dos detectan solos qué
cámara está conectada y con qué driver hablarle:

| Módulo | Ejecutable | Código | Para qué |
|---|---|---|---|
| **Cámara** | [`dist/camara.exe`](dist/camara.exe) | `camara.py` | visor en vivo, lectura RGB con decimales, perfiles de intensidad, dark frame, ajustes tipo ThorCam, guardado |
| **Polarimetría** | [`dist/polarimetro.exe`](dist/polarimetro.exe) | `polarimetro.py` | imagen de polarización píxel a píxel (Stokes) por el método estático, el dinámico y la calibración con polarímetro de referencia |

**Contenido**

1. [Instalación en Windows](#1-instalación-en-windows)
2. [Módulo de cámara](#2-módulo-de-cámara)
3. [Módulo de polarimetría](#3-módulo-de-polarimetría)
   - [3.1 Método estático](#31-método-estático)
   - [3.2 Método dinámico](#32-método-dinámico)
   - [3.3 Calibración con polarímetro de referencia](#33-calibración-con-polarímetro-de-referencia)
4. [Referencia técnica: cámara](#referencia-técnica-cámara)
5. [Referencia técnica: polarímetro](#referencia-técnica-polarímetro)

> Las capturas de pantalla son del programa real en **modo demo**, sin cámara conectada,
> por eso dicen `Tipo: DEMO`. En las de polarimetría, las fotos se simularon con la física
> del programa: un haz cuya polarización gira alrededor del centro y se vuelve elíptica
> hacia el borde, con una mancha que despolariza. Con una cámara real la ventana es la
> misma; solo cambia la imagen.

---

# 1. Instalación en Windows

No hace falta instalar Python ni ningún programa de Thorlabs o IDS. Los dos `.exe` traen
dentro todo: las librerías de la cámara y los paquetes de driver de las dos marcas.

**Requisitos:** Windows 10 u 11 de 64 bits, un puerto USB y permiso de administrador una
sola vez, para registrar el driver.

### Paso 1. Descargar los programas

- **Solo los programas:** abre [`dist/camara.exe`](dist/camara.exe) y
  [`dist/polarimetro.exe`](dist/polarimetro.exe) y pulsa **Download raw file** (icono de
  descarga, arriba a la derecha).
- **Todo el repositorio** (incluye los instaladores `.bat` de drivers): botón verde
  **Code → Download ZIP** y descomprímelo.

Guárdalos en una carpeta fija, por ejemplo `C:\camara_jafert\`. Los programas no se
instalan: se ejecutan desde donde estén.

### Paso 2. Abrirlos por primera vez

Doble click en `camara.exe`. Los ejecutables no están firmados digitalmente, así que
Windows puede mostrar **"Windows protegió su PC"** (SmartScreen). En ese caso pulsa
**Más información → Ejecutar de todas formas**. Si el antivirus lo pone en cuarentena,
agrégalo como excepción: es un falso positivo habitual de los programas empaquetados con
PyInstaller.

La primera apertura tarda unos segundos, mientras el `.exe` se descomprime en una carpeta
temporal. Sin cámara conectada, el programa ofrece seguir en **modo demo**: sirve para
conocer la interfaz.

### Paso 3. Instalar el driver de la cámara (una vez por PC)

1. Con la cámara **desconectada**, abre `camara.exe` (o `polarimetro.exe`) y pulsa
   **Instalar drivers**.
2. Acepta el permiso de administrador. El programa registra los drivers de Thorlabs y de
   IDS con `pnputil` y dice cuáles quedaron instalados. Cualquiera de los dos sirve para
   las dos marcas.

Alternativas equivalentes:
- Clic derecho → **Ejecutar como administrador** sobre
  [`drivers/Instalar_driver_ThorCam.bat`](drivers/Instalar_driver_ThorCam.bat) o
  [`drivers/Instalar_driver_uEye.bat`](drivers/Instalar_driver_uEye.bat).
- Desde una consola: `camara.exe --instalar-drivers`.

### Paso 4. Conectar y detectar

1. Conecta la cámara a un USB **del propio PC**, sin hubs ni extensiones. Windows termina
   de instalarla en unos segundos (*Administrador de dispositivos → Cámaras uEye /
   Thorlabs DCx*, sin signo amarillo).
2. Pulsa **Detectar cámara (Thorlabs/uEye)**. El panel *Cámara* muestra la marca, el
   modelo, la serie y el driver, y el visor arranca.

### Si algo falla

**Detectar cámara** le pregunta a Windows qué ve en el USB y explica el problema:

| Mensaje / síntoma | Causa | Qué hacer |
|---|---|---|
| Windows ve la cámara pero el SDK no | driver ausente, dañado o de otra versión | el programa ofrece **reinstalar los drivers** (borra los viejos y registra los incluidos) o **buscarlos en internet** (Windows Update, filtrado a cámaras Thorlabs/IDS) |
| La cámara aparece como `VID_0000`, código 43 | la cámara no arrancó: falla del enlace físico | otro **cable**, otro puerto; no es un problema de software |
| No aparece nada en el USB | cámara desconectada o sin alimentación | revisar conexión |
| Otro programa la tiene tomada | ThorCam o uEye Cockpit abiertos | cerrarlos y volver a detectar |

Las mismas acciones existen por consola: `camara.exe --reparar-drivers`,
`camara.exe --buscar-drivers` y `camara.exe --detectar` (lista lo conectado sin abrir la
ventana). Más detalles y la licencia de los drivers en [`drivers/LEEME.md`](drivers/LEEME.md).

### Dónde guarda cosas

| Qué | Dónde |
|---|---|
| Últimos ajustes de cada cámara (los comparten los dos programas) | `%APPDATA%\camara_jafert\ultimos_<modelo>_<serie>.json` |
| Calibración del polarímetro | `%APPDATA%\camara_jafert\calibracion_polarimetro.json` |
| Dark frame | `dark.npy`, en la carpeta desde donde se abrió el programa |
| Medidas del ROI | `medidas.csv`, en la misma carpeta |
| Imágenes y exportaciones | donde el usuario elija |

### Desde el código (opcional)

Para correr los `.py` sin los ejecutables hace falta [uv](https://docs.astral.sh/uv/)
(Python 3.11 o más nuevo). Las dependencias van declaradas en cada script (PEP 723) y `uv`
arma el entorno solo:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv run camara.py            # cámara
uv run polarimetro.py       # polarimetría
uv run camara.py --demo     # sin cámara
uv run polarimetro.py --self-test   # pruebas de la física
```

---

# 2. Módulo de cámara

`camara.exe` es el visor y la herramienta de fotometría. También es la base compartida:
el driver, los ajustes, el guardado y el estilo de la interfaz están escritos una sola
vez en `camara.py`, y el polarímetro los importa.

**Funcionalidades**

- **Detección automática** de cámaras Thorlabs DCx e IDS uEye, con la marca leída de la
  propia cámara (el driver no la dice). Cambia de demo a cámara real sin reiniciar.
- **Drivers incluidos**: instalación, diagnóstico del USB y reparación desde la propia
  ventana.
- **Visor en vivo continuo**, como ThorCam: 25 cuadros/s en la C1280R12C con el pixel
  clock por defecto (43 MHz). Siempre muestra el cuadro más reciente.
- **Lectura RGB con decimales** sobre un ROI de (2r+1)² píxeles, con desviación y error
  estándar. Los decimales salen de promediar en el espacio y en el tiempo, no del sensor
  (que entrega enteros de 8 bits).
- **Perfiles de intensidad** horizontal y vertical en vivo, por canal.
- **Medidas a CSV** con etiqueta, exposición, ganancia y número de píxeles.
- **Dark frame** por canal y por píxel.
- **Ajustes de cámara** con las siete pestañas de ThorCam (reloj, cuadros, exposición,
  ganancias, nivel de negro, binning/submuestreo, obturador, trigger, entradas/salidas),
  perfiles en JSON y **Restablecer todo**.
- **Respuesta lineal garantizada**: gamma y modos automáticos se apagan al abrir, y la
  interfaz avisa en rojo si algo rompe la linealidad.
- **Autoajustar luz**: lleva la imagen a escala midiendo (exposición, ganancias y nivel de
  negro) sin activar modos automáticos.
- **La exposición hace lugar**: si no entra en el cuadro, baja los cuadros por segundo y
  el reloj solos.
- **Última sesión por cámara**: los ajustes se recuerdan al reabrir.
- **Realce en pantalla** solo para mirar: las lecturas y los archivos usan los valores
  reales.
- **Guardado** en `.npy` (float64) y `.tiff` (float32), que conservan los decimales, o en
  `.png`/`.jpg` para mirar.
- **Diagnóstico USB** de cuadros perdidos y prueba de pixel clock (`--benchmark`).

## Tutorial

1. **Abrir el programa.** Detecta la cámara y prende el visor. El panel *Cámara* muestra
   tipo, resolución, pixel clock, cuadros/s, nivel de negro y ganancias. Si la cámara
   estaba apagada, conéctala y pulsa **Detectar cámara (Thorlabs/uEye)**.

   ![Ventana inicial de la cámara](docs/camara_01_inicio.png)

2. **Ajustar la captura** (panel *Captura*): exposición, ganancia, binning, frames
   promediados y radio del ROI. La barra de exposición actúa en vivo; el resto se aplica
   con **Aplicar**. **Autoajustar luz** lo hace solo. Conviene subir la exposición antes
   que la ganancia.

3. **Medir.** Al pasar el mouse sobre la imagen, el recuadro marca el ROI y debajo se lee
   **R, G, B e I** con decimales y su desviación. **Click izquierdo** fija el ROI;
   **click derecho** lo suelta. Escribe una *Etiqueta* y pulsa **Anotar medida en CSV**:
   la fila va a la tabla y a `medidas.csv`.

   ![Visor en vivo con el ROI fijado y dos medidas anotadas](docs/camara_02_visor_roi.png)

4. **Perfiles de intensidad.** **Perfil horizontal** y **Perfil vertical** abren dos
   gráficos con los canales R, G y B del corte que pasa por el ROI: cian el horizontal,
   magenta el vertical.

   ![Perfiles horizontal y vertical](docs/camara_03_perfiles.png)

5. **Ajustes de cámara...** abre las pestañas de ThorCam. Lo que la cámara no tiene sale
   desactivado. Los cambios se aplican en vivo y se recuerdan.

   ![Ventana de ajustes de cámara](docs/camara_04_ajustes.png)

6. **Dark frame y guardado.**
   - Con la tapa puesta, **Capturar dark** guarda el piso de oscuridad. Marca **Restar
     dark frame** para descontarlo.
   - **Guardar imagen...** escribe el frame promediado en el formato elegido.
   - **Diagnóstico USB** mide los cuadros perdidos.

---

# 3. Módulo de polarimetría

`polarimetro.exe` mide los cuatro **parámetros de Stokes** en cada píxel y arma la
**imagen de polarización**: cuánta luz está polarizada, en qué dirección vibra y con qué
elipticidad, en cada punto de la escena. La física es la de Goldstein, *Polarized Light*,
cap. 6. Usa la misma capa de cámara que `camara.exe`.

**Funcionalidades**

- **Tres modos** en el menú inicial: método estático, método dinámico y calibración con
  polarímetro de referencia.
- **Guía paso a paso**: para cada foto dice cómo poner la lámina y el polarizador. El
  botón **Ver esquema del montaje** dibuja el montaje de la serie en curso.
- **Imagen en construcción**: se rearma con cada foto tomada, sin esperar la serie
  completa.
- **Falso color**: tono = azimut, saturación = grado de polarización lineal, brillo = S₀.
- **Mapa de estados**: lineal 0°/45°/90°/135°, elíptica o circular derecha/izquierda, sin
  polarizar y sin señal, con leyenda.
- **Elipse por píxel**: click en la imagen y se dibuja la elipse de polarización de ese
  punto, con su azimut, elipticidad, DOP y sentido de giro.
- **Esfera de Poincaré**: una tercera vista, en su ventana, con el estado promedio del haz
  o la distribución de los píxeles ([sección 3.5](#35-esfera-de-poincaré)).
- **Controles de sanidad**: aviso de DOP > 1 (fotos que no describen el mismo estado),
  residuo del ajuste en el dinámico, aviso de offset sin dark frame y de ajustes que
  rompen la linealidad.
- **Calibración** de la matriz del instrumento con un polarímetro de punto, con informe
  de errores y estimación del retardo real de la lámina.
- **Retardo arbitrario**: los tres modos aceptan una lámina de cualquier retardo δ (no solo
  90°) y avisan si ese δ pierde algún parámetro de Stokes o multiplica el ruido
  ([sección 3.4](#34-lámina-de-retardo-arbitrario-no-solo-90)).
- **Exportación** de las fotos y de los mapas de Stokes en `.npz` float64, más el falso
  color en PNG.

![Menú de modos del polarímetro](docs/polarimetro_01_menu.png)

## 3.1 Método estático

Cuatro fotos con elementos fijos. Las tres primeras se toman sin lámina y con el analizador
a 0°, 45° y 90°. La cuarta, con la lámina de cuarto de onda puesta (eje rápido a 0°) y el
analizador a 45°. La inversión es exacta, sin ajuste. Antes de empezar, el programa pide el
**retardo δ de la lámina** (90° si es un cuarto de onda exacto; si no, el que tenga a la
longitud de onda de la fuente).

**Esquema experimental**

![Esquema del método estático](docs/esquema_estatico.png)

| Medida | Lámina λ/4 | Analizador | Entrega |
|---|---|---|---|
| 1 | fuera | 0° | I₁ = (S₀ + S₁)/2 |
| 2 | fuera | 45° | I₂ = (S₀ + S₂)/2 |
| 3 | fuera | 90° | I₃ = (S₀ − S₁)/2 |
| 4 | eje rápido a 0° | 45° | I₄ = (S₀ + S₂ cos δ + S₃ sin δ)/2 |

Con δ = 90° la cuarta medida es I₄ = (S₀ + S₃)/2. El orden del haz es
**luz → lámina → analizador → cámara**. Al revés, el analizador deja pasar luz ya lineal y
S₃ no se puede medir.

**Uso**

1. Elige **Método estático**, escribe el retardo de la lámina y pulsa **Comenzar las 4
   medidas**. Si el retardo no sirve bien, la pantalla lo dice en rojo
   ([3.4](#34-lámina-de-retardo-arbitrario-no-solo-90)).

   ![Configuración del método estático: retardo de la lámina](docs/polarimetro_13_estatico_config.png)

   Después el visor arranca y el panel *Montaje para esta medida* dice cómo colocar los
   elementos.

   ![Guía de la medida 1 del método estático](docs/polarimetro_02_guia.png)

2. Coloca los elementos y pulsa **Tomar fotografía**; repite las cuatro. **Repetir el
   paso anterior** descarta la última. Con las tres primeras ya se ve la parte lineal; con la
   cuarta, la completa.

   ![Imagen de polarización con la serie completa](docs/polarimetro_03_imagen.png)

3. **Elipse por píxel**: click en un punto de la imagen de polarización.

   ![Elipse de polarización de un píxel](docs/polarimetro_04_elipse.png)

4. **Mapa de estados**: clasifica cada píxel y muestra la leyenda.

   ![Mapa de estados](docs/polarimetro_05_estados.png)

5. **Exportar datos...** guarda las fotos y los mapas.

## 3.2 Método dinámico

El polarizador queda **fijo a 0°** y la lámina de cuarto de onda **gira** entre tomas. Tú
eliges cuántas tomas (N), el ángulo inicial y el recorrido (360° o 180°). El programa
calcula el ángulo de cada toma, `θₖ = inicio + k·recorrido/N`, y vuelve a contar desde 0
al pasar de 360°. Los Stokes salen por mínimos cuadrados sobre la modulación de Goldstein,

`I(θ) = ½[A − B sin2θ + C cos4θ + D sin4θ]`, con S₀ = A − C, S₁ = 2C, S₂ = 2D, S₃ = B
(con un cuarto de onda exacto). Con un retardo δ cualquiera los coeficientes cambian,
`A = S₀ + S₁(1+cos δ)/2`, `B = S₃ sin δ`, `C = S₁(1−cos δ)/2`, `D = S₂(1−cos δ)/2`, y el
programa usa la fila exacta de Mueller de cada toma
([3.4](#34-lámina-de-retardo-arbitrario-no-solo-90)).

**Esquema experimental**

![Esquema del método dinámico](docs/esquema_dinamico.png)

**Uso**

1. Elige **Método dinámico** y configura la serie. El programa lista los ángulos de la
   lámina y no deja empezar con un N que no separa los cuatro Stokes. Sobre 360°, N = 4,
   6 y 8 fallan, porque el término en 4θ se confunde con los otros. En ese caso sugiere el
   N válido más cercano. Si la lámina no retarda 90° exactos, escribe su retardo: con
   δ fuera del rango recomendado la pantalla avisa en rojo y, al empezar, pide confirmación.

   ![Configuración del método dinámico](docs/polarimetro_06_dinamico_config.png)

2. Para cada toma, gira la lámina al ángulo indicado y pulsa **Tomar fotografía**. En
   cuanto las tomas alcanzan, la imagen aparece y mejora con cada una. El panel informa
   el **residuo del ajuste**: si pasa del 5 %, algo no cuadra (un ángulo mal puesto, la
   luz cambió, algo se movió).

   ![Serie dinámica a medias: 10 de 16 tomas](docs/polarimetro_07_dinamico_parcial.png)

   ![Serie dinámica completa](docs/polarimetro_08_dinamico_completo.png)

3. Al exportar, el `.npz` guarda además el ángulo de cada toma y el retardo usado.

> **Un retardo mal supuesto no deja residuo:** el ajuste cierra igual pero los Stokes
> salen corridos. Por eso conviene calibrar, porque la calibración mide el retardo real.

## 3.4 Lámina de retardo arbitrario (no solo 90°)

Una lámina «de cuarto de onda» casi nunca retarda 90° exactos, y las acromáticas menos aún.
No hace falta: **los dos métodos y la calibración funcionan con cualquier retardo δ, si
lo conoces**. Escríbelo en la pantalla de configuración (en grados; solo cuenta δ módulo
360°, así que 450° es 90° y −90° es 270°). La lámina del polarímetro es la que *analiza*,
no la que genera estados: no necesita producir luz circular perfecta, solo convertir en
lineal la componente circular que llega.

**Qué se pierde al alejarse de 90°.** Cada parámetro de Stokes se mide con un coeficiente
que depende de δ; el ruido de la cámara se multiplica por su inverso:

| Parámetro | Coeficiente | Ruido frente a δ = 90° | Se pierde en |
|---|---|---|---|
| S₃ (dinámico) | sin δ | 1 / \|sin δ\| | δ = 0°, 180°, 360° |
| S₃ (estático) | S₃ = (2I₄ − (1−cos δ)(I₁+I₃) − 2cos δ·I₂)/sin δ, arrastra el ruido de las otras fotos | √(1 − ⅔cos δ + cos²δ) / \|sin δ\| | δ = 0°, 180°, 360° |
| S₁ y S₂ (dinámico) | (1 − cos δ)/2 | 1 / (1 − cos δ) | δ = 0°, 360° |
| S₀ (dinámico) | S₀ = A − C(1+cos δ)/(1−cos δ) | √[(1 + 2k²)/3], k = (1+cos δ)/(1−cos δ) | δ = 0°, 360° |

Y las zonas útiles, con la regla «el ruido como mucho se duplica»:

| Método | Rinde bien | Qué pasa fuera |
|---|---|---|
| Estático | δ de 32° a 135° (y 225° a 328°); peor por encima de 90° que por debajo | S₃ ruidoso; S₀, S₁ y S₂ no dependen de δ |
| Dinámico | δ de 66° a 150° (y 210° a 294°) | por debajo de 66°, S0, S1 y S2 ruidosos; por encima de 150°, S3 |

- **δ = 180° (media onda)**: S₀, S₁ y S₂ se miden, pero **S₃ no**. El programa lo rechaza.
- **δ = 0° o 360° (sin retardo)**: no hay S₃ y el dinámico tampoco separa S₁ de S₀. Se rechaza.
- **Entre medias** (por ejemplo δ = 45° en el dinámico, o 20° en el estático): el programa
  **avisa en rojo** qué parámetros pierden y cuánto, y al comenzar pide confirmar. Se puede
  medir, pero con más ruido: si dejas δ = 20° en el estático, S₃ tiene 3 veces el ruido.
  Cerca de 0° o 180° (ruido ×10 o más) el aviso dice «casi inservible».

  ![Aviso en rojo con un retardo de 50° en el método dinámico](docs/polarimetro_14_retardo_aviso.png)
- **δ y 360° − δ** (por ejemplo 100° y 260°) se distinguen solo por el signo de S₃: es el
  eje rápido contra el lento. Si inviertes el eje, S₃ sale con el signo cambiado.

**La calibración absorbe el retardo real.** Como W se mide con estados conocidos, no
depende del δ nominal que escribas. El informe estima el δ real (en el estático, de la
cuarta fila de W; en el dinámico, ajustando el modelo ideal) y **avisa si cae en una zona
donde el método rinde mal**. Un δ real mayor que 180° aparece como 360° − δ con el eje
marcado como lento. Con la calibración no hace falta conocer δ de antemano, pero sí que
no esté cerca de 0°, 180° o 360°: ahí W pierde una columna y ninguna calibración la
recupera.

## 3.3 Calibración con polarímetro de referencia

Los dos métodos suponen elementos ideales: una lámina con el retardo que escribes (90° si
es un cuarto de onda exacto), ejes en su cero y polarizadores perfectos. La calibración mide cómo responde de verdad el polarímetro de
imagen. Cada foto de una serie es una combinación lineal de los Stokes del haz, `I = W·S`.
Se envían estados de polarización conocidos, que mide un **polarímetro de punto de
referencia**, y se ajusta la **matriz del instrumento W** a lo que ve la cámara. W absorbe
el retardo real de la lámina, los desfases de los ejes y la extinción finita de los
polarizadores.

**Esquema experimental**

![Esquema de la calibración](docs/esquema_calibracion.png)

- **Generador de estados:** láser He-Ne de 632.8 nm, atenuador (filtro ND o un polarizador
  que se gira), polarizador generador P_gen y, para los estados circulares y elípticos,
  una lámina QWP_gen.
- **Plano de referencia:** ahí se pone el polarímetro de punto, en una montura abatible.
  Mide el estado, se retira, y la cámara toma su serie con el mismo estado.
- **Polarímetro de imagen:** la lámina y el polarizador del método que se calibra, y la
  cámara, sin moverlos entre estados.

**Estados sugeridos** (el programa los propone en orden):

| Estado | Cómo armarlo |
|---|---|
| H | P_gen a 0°, sin QWP_gen |
| V | P_gen a 90° |
| +45 | P_gen a 45° |
| −45 | P_gen a 135° |
| R | P_gen a 0° + QWP_gen con eje rápido a +45° |
| L | P_gen a 0° + QWP_gen con eje rápido a −45° |
| elíptico | P_gen a 0° + QWP_gen a +22.5° |

Hacen falta al menos H, V, ±45, R y L. Con H, V, ±45 y un solo circular hay ambigüedad:
los cuatro lineales están en un plano y la potencia de cada estado, que no se conoce, se
confunde con la escala del instrumento. El programa no deja calcular hasta que los estados
alcanzan. Con el 7.º estado (elíptico) se agrega una **validación cruzada**.

**Uso**

1. Elige **Calibración con polarímetro de referencia**. La pantalla muestra el esquema y los
   pasos en orden. Elige la serie a calibrar: dinámica con sus N tomas, o estática. Escribe
   el **desfase de azimut** del polarímetro de referencia: su lectura con un polarizador
   alineado al polarizador fijo de la cámara. Marca **invertir S3** si el polarímetro usa la
   convención de giro contraria. Con P_gen a 0° y QWP_gen a +45°, este programa da S₃ > 0.

   ![Configuración de la calibración](docs/polarimetro_09_calibracion_config.png)

2. **Por cada estado:**
   1. Arma el estado.
   2. Mídelo con el polarímetro de referencia.
   3. Retíralo.
   4. Toma la serie completa de la cámara.
   5. Escribe azimut, elipticidad y DOP y pulsa **Guardar estado**.

   La lista de estados guardados y lo que falta se ven en el panel. Si algo sale mal hay tres
   botones para repetir, de lo más chico a lo más grande:

   | Botón | Qué hace |
   |---|---|
   | **Repetir el paso anterior** | descarta la última foto de la serie en curso y vuelve a pedirla |
   | **Repetir la serie de este estado** | borra las fotos tomadas del estado en curso y empieza la serie desde la primera |
   | **Repetir el estado anterior** | descarta el último estado guardado, lo deja listo para medir de nuevo y **devuelve su lectura** (azimut, elipticidad, DOP) a los campos: si lo que estaba mal era un número escrito, se corrige sin volver a medir la referencia |

   Al descartar un estado, el que se sugiere vuelve a ser ese mismo y cualquier cálculo hecho
   con los estados anteriores deja de valer hasta calcular otra vez.

   ![Calibración: estado 5 de 7, serie tomada y lectura escrita](docs/polarimetro_10_calibracion_estado.png)

   La imagen de la derecha usa todavía el modelo ideal. Con este instrumento imperfecto
   (simulado con una lámina de 84°) el residuo ya marca que algo no cuadra.

3. **Calcular calibración.** El informe muestra, por estado, la lectura de referencia y lo
   que mide la cámara sin calibrar y calibrada, con el **error en la esfera de Poincaré**.
   También trae la validación cruzada y el **retardo real de la lámina** (en el dinámico,
   además los desfases del eje rápido y del polarizador), con un aviso si cae en una zona
   donde el método no sirve. Si el desfase de la lámina sale cerca
   de ±90°, el eje marcado como rápido es el lento. La calibración queda guardada;
   **Exportar copia...** guarda el JSON y el informe en texto.

   ![Resultado de la calibración](docs/polarimetro_11_calibracion_resultado.png)

4. **Medir calibrado.** En toda medida con el mismo método y los mismos ángulos aparece la
   casilla **Usar calibración**. Una W vale solo para la serie con la que se midió. Si se
   mueve algo del polarímetro de imagen, hay que recalibrar.

   ![Medida dinámica con la calibración aplicada](docs/polarimetro_12_medida_calibrada.png)

## 3.5 Esfera de Poincaré

El botón **Esfera de Poincaré** (debajo de *Mapa de estados* y *Elipse por píxel*) abre una
ventana con la esfera. Cada estado de polarización es un punto `(S₁, S₂, S₃)/S₀`: los seis
estados cardinales están rotulados (H, V, +45, −45, R, L), el ecuador son los lineales, los
polos son circular derecha e izquierda y un estado parcialmente polarizado cae **dentro**, a
distancia DOP del centro. La esfera es 3D y se maneja con el ratón:

- **Arrastrar** (botón izquierdo): girarla.
- **Rueda**: acercar o alejar, sin mover lo que está bajo el cursor (de ×0.5 a ×8). También los botones **+** y **−**.
- **Botón derecho**, o **Mayús + arrastrar**: moverla dentro del cuadro, para mirar de cerca una zona de la nube.
- **Girar**: gira sola alrededor del eje S₃, para ver la nube desde todos lados.
- **Desde el polo** y **Desde el ecuador**: vistas fijas. Desde el polo, los lineales forman un círculo y se lee el azimut.
- **Doble click** o **Reiniciar vista**: vuelve a la posición, el zoom y el desplazamiento iniciales.

La esfera se actualiza sola con cada medida. Lo que queda fuera del cuadro al acercar no se
dibuja; no se acumula en el borde.

![Esfera vista desde el polo con zoom](docs/polarimetro_18_esfera_polo_zoom.png)

Tiene dos opciones:

![Esfera de Poincaré, opción Promedio: el estado del haz como un punto](docs/polarimetro_15_esfera_promedio.png)

- **Promedio.** El estado de polarización de todo el haz como un solo punto. El programa
  **detecta dónde vive el haz** y promedia solo ahí, sin el fondo negro: suaviza S₀, toma
  como pico un percentil alto (un píxel caliente no manda) y se queda con la región
  conectada más grande por encima del 20 % del pico. El punto es la suma de los Stokes sobre
  esa región, o sea el promedio ponderado por potencia, lo que mediría un polarímetro de
  punto que recoge todo el haz. Se dibuja con su proyección sobre la superficie (el estado
  que tendría con DOP = 1), y debajo van el azimut, la elipticidad, el DOP y cuánta imagen
  ocupa el haz.
- **Píxeles.** Un punto por cada píxel del haz, dibujado como **densidad** (más brillante
  donde caen más píxeles, en escala logarítmica; la cara de atrás de la esfera más tenue)
  con el promedio encima como una cruz. Vale la pena porque dice cosas que el promedio
  esconde: una nube pequeña y redonda es un haz uniforme; una nube alargada hacia el
  centro son píxeles tenues con mucho ruido; dos nubes separadas son un haz con zonas de
  distinta polarización, aunque el promedio quede cerca del centro. Los puntos se dibujan
  donde se midieron, sin forzarlos a la superficie: un píxel ruidoso cae dentro, y un DOP
  mayor que 1 (fotos incoherentes) cae fuera.

Un haz uniforme (un solo estado, con el ruido de las fotos) da una nube pequeña y compacta
alrededor del promedio:

![Esfera de Poincaré, opción Píxeles, haz uniforme](docs/polarimetro_16_esfera_pixeles_uniforme.png)

Un haz con zonas distintas lo muestra directamente. Aquí, polarización lineal radial (todos
los azimuts, que dibujan el ecuador como un anillo) más un disco circular derecho (la mancha
cerca del polo R). El promedio cae casi en el centro, con DOP 0.06, pero el DOP medio por píxel
es 0.85: cada píxel está polarizado, el promedio no.

![Esfera de Poincaré, opción Píxeles, haz con zonas de distinta polarización](docs/polarimetro_17_esfera_pixeles_estructura.png)

Para distinguir *despolarización* de *variación espacial* el panel da, en la opción de
píxeles, el **DOP medio por píxel** y la **dispersión** (ángulo RMS entre los píxeles y el
estado promedio). Un haz mitad horizontal y mitad vertical da un DOP del promedio ≈ 0 pero
un DOP por píxel ≈ 1: cada píxel está polarizado, el promedio no. La dispersión solo se
define si el promedio conserva algo de dirección (DOP del promedio mayor que 0.2); si no,
dice «n/d».

> **Lo que cuenta en la medida real:**
> - El láser debe estar estable durante cada serie (encendido 30–60 min antes).
> - No cambies la exposición dentro de una serie. Entre un estado y otro sí se puede,
>   porque la potencia de cada estado se ajusta sola.
> - Sin saturar: el programa avisa si más del 1 % del haz satura.

---

# Referencia técnica: cámara

## Uso

Sin argumentos abre la **interfaz gráfica** (Tkinter), que es la forma normal de
usarlo — no hace falta la terminal:

```bash
uv run camara.py
```

La ventana se ve en las capturas de la [sección 2](#2-módulo-de-cámara).

El estilo es **nocturno tipo cyberpunk** (fondo casi negro, acentos de neón
cian y magenta). Aparte del gusto, en un laboratorio de óptica se trabaja a
oscuras: una ventana blanca encandila y mete luz parásita en la medida.

La **barra de exposición** la aplica en vivo, sin pasar por *Aplicar*: es el
parámetro que uno busca a tientas hasta que la señal entra en escala, y con el
visor corriendo se ve el efecto al instante. El rango sale de la propia cámara
(`is_Exposure` con `RANGE_MIN`/`RANGE_MAX`), y el valor que se muestra es el que
devolvió el hardware, que redondea al reloj real.

## Perfiles de intensidad

Los botones **Perfil horizontal** y **Perfil vertical** abren, a la derecha de
la imagen, dos gráficos apilados que se actualizan en vivo. La recta se planta
**donde uno hace click** sobre la imagen (click derecho suelta el ROI), y queda
dibujada sobre ella: cian la horizontal, magenta la vertical, igual que el borde
de su panel.

Cada gráfico traza los tres canales R, G y B del corte completo, con grilla en
64/128/192 y una marca punteada en la posición del ROI. La imagen se queda con
todo el ancho que sobra: la columna de perfiles es de ancho fijo y desaparece
cuando los dos están apagados.

Para dibujar, el corte se submuestrea a los píxeles que entran en el ancho del
panel. Se submuestrea en vez de promediar a propósito: un promedio escondería
los picos angostos, que son justo lo que uno busca en un perfil.

Los botones de guardado y de medida **se habilitan al iniciar el visor en
vivo**, que es cuando existe un frame promediado para escribir.

## Detección de la cámara

Las DCx de Thorlabs son uEye de IDS con otra marca: comparten identificador USB
(`VID_1409`), API y constantes. Por eso el driver no dice la marca: una uEye enlazada
al driver de Thorlabs solo aparece por `uc480_64.dll`. El programa pregunta por las
dos DLL y le lee la marca a la propia cámara:

| Evidencia, de más a menos fuerte | Ejemplo |
|---|---|
| Fabricante grabado en la cámara (`is_GetCameraInfo`) | `IDS GmbH` → IDS uEye |
| Prefijo comercial del modelo | `DCU224C` → Thorlabs, `UI-1540` → IDS |
| Driver uEye (uc480 no prueba nada, también toma cámaras IDS) | `uEye_api_64` → IDS |

`uc480_64.dll` y `uEye_api_64.dll` **no pueden convivir en un proceso**: la segunda
falla al cargar con `WinError 1114`. Se carga una a la vez, así que **Detectar** cierra
primero la cámara propia. También sirve para el caso habitual de haber abierto el
programa antes de prender la cámara, o haber cambiado de puerto. Si ninguna responde,
le pregunta a Windows y distingue "no hay nada en el USB" de "la cámara no arrancó"
(código 43), que el SDK no sabe diferenciar.

```bash
uv run camara.py --detectar        # lista lo conectado, sin abrir la GUI
uv run camara.py --driver ueye     # fuerza un driver: auto (por defecto), uc480 o ueye
```

## Ajustes de cámara

**Ajustes de cámara...** abre las mismas pestañas de *Camera Settings* de ThorCam, en
los dos programas. Lo que la cámara no declara sale desactivado:

| Pestaña | Contiene |
|---|---|
| Cámara | pixel clock, cuadros por segundo y exposición (mantener, máximo, automática, larga), cuadros perdidos |
| Imagen | ganancia master, gain boost, nivel de negro, ganancias R/G/B, balance de blancos, gamma |
| Mejora de imagen | realce de bordes, saturación U/V |
| Binning/Submuestreo | factores horizontal y vertical, espejo |
| Obturador | modo de obturador, modo logarítmico |
| Trigger | software o flanco, tiempo de espera, retardo, estado de la entrada |
| Entrada/Salida | flash (modo, retardo, duración), PWM, GPIO 1 y 2 |

Abajo: **Guardar/Cargar perfil** (JSON, se puede pasar entre cámaras: lo que una no
tiene se salta) y **Restablecer todo**, que vuelve a la cadena lineal.

Los ajustes se aplican en vivo. La interfaz **avisa en rojo mientras se esté fuera de
la cadena lineal** (gamma, modos automáticos, realce, saturación...), porque ahí Malus
y Stokes dejan de valer. Las ganancias manuales no avisan: multiplicar por una
constante sigue siendo lineal. En el polarímetro, además, cambiar un ajuste con la
serie empezada pide repetirla.

Diferencias con ThorCam, a propósito: la ganancia master de la C1280R12C sale
desactivada (ThorCam muestra un control que no hace nada: el SDK acepta el valor y la
lectura sigue en 0), y al abrir se aplica la cadena lineal en vez de los últimos
valores que haya dejado ThorCam.

## Otros modos

El menú de texto viejo sigue disponible, y también el visor de OpenCV:

```bash
uv run camara.py --menu            # menu interactivo en la terminal
uv run camara.py --viewer -a 8 -R 5   # visor de OpenCV, sin la GUI
uv run camara.py --demo            # sin camara conectada (abre la GUI)
uv run camara.py --self-test       # tests
uv run camara.py --benchmark       # tasa de error del enlace USB
```

## Guardado

| Formato | Por píxel | Para qué |
|---|---|---|
| **`.npy`** (por defecto) | `float64` exacto | medir |
| `.tiff` | float de 32 bits | medir, y abrirlo en ImageJ/Fiji |
| `.png` | entero 0..255 | mirar, informes |
| `.jpg` | entero 0..255, con pérdida | mirar, compartir |

Los dos primeros conservan los decimales; PNG y JPG redondean. Los decimales no
salen del ADC — que entrega enteros de 8 bits — sino de sumar señal: binning en
el CCD, promedio espacial del ROI y promedio temporal de varios frames. Lo que
se guarda es el frame ya promediado (y con el dark restado, si está activado),
así que sus valores son fraccionarios de verdad.

En el visor de OpenCV (`--viewer`) la tecla `c` hace el mismo guardado rápido,
escribiendo los dos formatos con timestamp.

## Binning por hardware

Lo que admite cada cámara se le pregunta a ella: la DCU224C ofrece 2x, 3x y 4x
vertical; la C1280R12C no tiene binning, pero sí submuestreo 2x, 4x y 8x (que descarta
píxeles en vez de sumarlos: da velocidad, no SNR).

El CCD suma la carga de varias filas **antes del ADC**, asi que la mejora es
analogica y ocurre antes del ruido de lectura. Medido sobre una DCU224C a 20 ms:

| Modo | Alto | SNR relativo |
|------|-----:|-------------:|
| sin binning | 1024 | 1.00x |
| 2x vertical | 512 | 1.62x |
| 3x vertical | 341 | 2.22x |
| 4x vertical | 256 | 2.34x |

Cuesta resolucion vertical, que para medir un punto no importa.

**Advertencia:** el sensor es Bayer y las filas alternan filtros de color, asi
que al binear se mezclan. Con binning los canales R/G/B dejan de ser colores
limpios. Para fuente monocromatica da igual; si el color importa, binning 1x.

## Dark frame

El sensor tiene un piso de oscuridad distinto en cada canal (del orden de
25/19/13 en la DCU224C). Ese offset es sistematico: no se va promediando y
aplasta el contraste de las señales debiles. La GUI tiene el boton para
capturarlo con la tapa puesta; queda en `dark.npy` y se resta automaticamente.
En el visor de OpenCV se activa y desactiva con la tecla `d`.

## De dónde sale la precisión sub-nivel

La primera y más eficaz ganancia **la aporta la cámara**, no el software: el
binning suma la carga de varias filas **dentro del CCD, antes del ADC**. Es una
operación analógica que ocurre antes del ruido de lectura, y por eso rinde más
que cualquier procesamiento posterior. Medido sobre esta DCU224C: **2.34× de
relación señal-ruido** con binning 4x. Eso es hardware puro.

Sobre esa base, el programa suma señal en dos etapas más:

| Etapa | Dónde ocurre | Ganancia |
|-------|--------------|----------|
| Binning | en el CCD, antes del ADC | 2.34× SNR (medido) |
| Promedio espacial del ROI | (2r+1)² píxeles | ÷√n en el error |
| Promedio temporal | varios frames (`-a`) | ÷√N en el error |

Conviene saber qué entrega el sensor para no atribuirle de más: cada fotosito
sale del ADC como un **entero de 0 a 255**. No hay mayor profundidad
disponible — los modos de 10, 12 y 16 bits los rechaza con
`IS_INVALID_COLOR_FORMAT`, verificado sobre la cámara. Ningún ADC entrega
fracciones; los decimales aparecen al sumar señal, que es el procedimiento
estándar en fotometría cuantitativa.

Lo que importa para un ajuste es la **incertidumbre**, y el CSV la guarda: el
error estándar de la media por canal. Con binning 4x, ROI de 11×11 y 8 frames
baja al orden de **0.02 niveles**, es decir precisión equivalente a unos 12
bits partiendo de un sensor de 8. Se paga en tiempo, no en resolución.

## Respuesta lineal

Al abrir la cámara se apagan gamma (queda en 1.0), gamma de hardware,
auto-ganancia, auto-exposición, balance de blancos automático, corrección de
color, gain boost y compensación de negro. Cualquiera de esas etapas rompe la
proporcionalidad entre señal e intensidad incidente y deforma una curva de
Malus. Por el mismo motivo conviene subir exposición antes que ganancia.

La DCU224C tiene un piso de oscuridad de unos 19 niveles, distinto por canal
(R 25, G 19, B 13 con la tapa puesta). Para medidas absolutas hay que capturar
un dark frame y restarlo.

**La uEye C1280R12C es distinta:** con el nivel de negro en 0, su piso queda bajo el
ADC en R y B, que dan exactamente 0 a oscuras (G da 6). Una señal débil en esos canales
se pierde y restar el dark no la recupera; el programa lo avisa debajo de la lectura.
Se arregla subiendo **Nivel de negro** en *Ajustes > Imagen*: suma una constante, así
que no rompe la linealidad. Con 50, a oscuras se mide R 3.1, G 9.0, B 3.1. El dark
frame hay que capturarlo con ese mismo valor. Conviene guardarlo en un perfil.

**Si la imagen sale negra** y ThorCam sí ve el patrón, suele faltar exposición o ganancia:
el programa arranca en 20 ms y con las ganancias de fábrica. **Autoajustar luz**, en los
dos programas, sube primero la exposición, después las tres ganancias por igual, y por
último el nivel de negro si algún canal quedó recortado en cero. Deja esos valores fijos: no
activa ningún modo automático, así que la respuesta sigue siendo lineal. Si termina diciendo
*falta luz*, la cámara llegó a su límite (en la C1280R12C, unos 984 ms) y hay que revisar la
fuente o el haz.

**Después de autoajustar hay que capturar otro dark frame** con la tapa puesta: si algún valor
cambió, el anterior ya no corresponde y el programa deja de restarlo. El nivel de negro suma
la misma constante a todas las fotos, así que en el polarímetro S1, S2 y S3 no lo notan, pero
sin restar el dark S0 sube y el DOP baja; la interfaz lo avisa. `polarimetro` lee `dark.npy` al
abrir y no comprueba con qué ajustes se capturó: al cambiarlos, captura uno nuevo en `camara`.

Pedir una exposición que no entra en el cuadro actual baja solos los cuadros por segundo y
el pixel clock, que se recuperan al volver a una exposición corta. En ThorCam el color se ve
más saturado porque usa saturación 164: multiplica R y vacía G y B, así que no sirve para medir.

**Realzar en pantalla** quita el piso de cada canal y multiplica lo que se dibuja por el factor
que muestra la casilla. Es solo para mirar: las lecturas, los archivos guardados y los Stokes
siguen usando los valores reales.

**El visor en vivo transmite en continuo**, como ThorCam, y muestra siempre el cuadro más
reciente. Con la C1280R12C da 25 cuadros/s con el pixel clock por defecto, 43 MHz, y 14 con los
24 MHz de fábrica, frente a 7 de la versión anterior. Si una cámara admite menos de
43 MHz, se usa su máximo. Una sesión guardada trae su propio pixel clock y manda sobre
el valor por defecto. Nunca puede superar 1 ÷
exposición: con 900 ms va a ~1 cuadro/s, así que para alinear conviene una exposición corta con
**Realzar en pantalla**. Tras cada cambio de ajuste se descarta un cuadro, porque el sensor aplica
el cambio con un cuadro de atraso. Con trigger externo o por software se captura foto a foto.

**Los últimos ajustes se recuerdan** por cámara, en `%APPDATA%\camara_jafert`, y los dos programas
los comparten. Al abrir se indica qué se cargó. No se recuerdan trigger, flash, PWM ni GPIO, y
los valores pedidos por línea de comandos mandan sobre lo guardado. Para una medida, confirma
la exposición y las ganancias que muestra la ficha.

## Plataformas

La captura necesita el SDK **DCx Camera Support** de Thorlabs o el de **IDS uEye**,
que existen para Windows y Linux/amd64 únicamente. **No hay driver para macOS**, ni de
Thorlabs ni de IDS, que es el fabricante original de estas cámaras.

| | Captura | Demo, tests y análisis |
|---|---|---|
| Windows + SDK | sí | sí |
| macOS | no | sí |
| Linux amd64 | requiere adaptar el cargador a `libueye_api.so` | sí |

El módulo declara los tipos de Windows a mano en lugar de importar
`ctypes.wintypes`, así que se importa en cualquier sistema. Fuera de Windows,
`UC480Camera` falla con un mensaje explícito y el resto del programa funciona
igual: `--demo`, `--self-test` y cualquier análisis sobre CSV ya guardados.

Portar el driver a macOS no es recompilar: el protocolo USB de uEye es
propietario y sin documentar, y el driver le sube firmware a la cámara al
conectarla (el PID cambia de `1000` a `2240` en ese momento). Sería un
proyecto de ingeniería inversa, no una adaptación.

Aparte del SDK, lo único que hace falta es [uv](https://docs.astral.sh/uv/).

## Generar un .exe (Windows)

Para distribuir el visor a una maquina sin `uv` ni Python, se empaqueta con
[PyInstaller](https://pyinstaller.org/) en modo *onefile*:

```bash
pip install numpy opencv-python questionary rich pytest pyinstaller
PAQUETES='--add-data drivers/DCx_USB_Driver_Package;drivers/DCx_USB_Driver_Package
          --add-data drivers/uEye_USB_Driver_Package;drivers/uEye_USB_Driver_Package'
pyinstaller --clean --onefile --name camara --windowed $PAQUETES \
            --add-data "camara.py;." camara.py
pyinstaller --clean --onefile --name polarimetro --windowed $PAQUETES \
            --add-data "polarimetro.py;." --add-data "camara.py;." polarimetro.py
```

Los `.exe` quedan en `dist/` y corren standalone: doble click abre la
interfaz gráfica, sin ninguna terminal detrás. Los modos de línea de comandos
(`--demo`, `--viewer`, `--self-test`, `--benchmark`) siguen funcionando si se lo
invoca con argumentos; `--menu`, que es interactivo, hay que lanzarlo desde una
consola real porque el ejecutable ya no trae una propia.

Dos detalles del empaquetado:

- `--windowed` es lo que evita la terminal negra. A cambio el ejecutable no
  tiene consola propia, así que al arrancar con argumentos el programa se
  engancha a la consola desde la que lo llamaron (`AttachConsole`) para que
  `--self-test` y `--benchmark` puedan imprimir ahí.
- `--add-data` es necesario porque `--self-test` invoca a pytest sobre el
  propio archivo fuente, y PyInstaller no lo deja en disco a menos que se
  declare explícitamente como dato.

- Los `--add-data` de `drivers/` embeben las DLL y los paquetes de driver, para que
  el botón **Instalar drivers** funcione sin nada más. `--clean` evita que PyInstaller
  reutilice un `.exe` anterior.

La captura real necesita además registrar el driver en esa máquina, una vez y con
permiso de administrador: **Instalar drivers**, o `camara.exe --instalar-drivers`.

## Nota sobre el enlace USB

La DCU224C mueve 3.93 MB por frame en color sobre USB 2.0. En el equipo donde
se desarrolló esto, `is_FreezeVideo` devuelve `IS_TRANSFER_ERROR` de forma
intermitente en buena parte de las capturas, y la tasa de error escala con los
bytes por frame en lugar de con la velocidad, lo que apunta al cable o al
conector más que al ancho de banda. El visor lo absorbe con reintentos y
descartando frames, y muestra la tasa de pérdida en pantalla.

`--benchmark` mide esa tasa para cada pixel clock; sirve para comparar cables
con números en vez de intuición. Un enlace sano debería dar ~0% en todas las
filas.

---

# Referencia técnica: polarímetro

```bash
uv run polarimetro.py              # interfaz grafica
uv run polarimetro.py --demo       # sin camara
uv run polarimetro.py --self-test  # tests de la fisica
```

Arma la **imagen de polarización** píxel a píxel: mide los cuatro parámetros de
Stokes y de ahí saca, para cada punto de la escena, cuánta luz está polarizada,
en qué dirección vibra y con qué elipticidad.

Abre en un menú con tres modos (uso paso a paso en la [sección 3](#3-módulo-de-polarimetría)):

- **Método estático** — polarizador lineal y lámina cuarto de onda fijos (de cualquier
  retardo conocido).
- **Método dinámico** — cuarto de onda rotante y polarizador lineal fijo, con
  tantas tomas como se elijan. Falta validarlo con una lámina real girando.
- **Calibración con polarímetro de referencia** — mide la matriz real del
  instrumento con estados conocidos y la aplica después a las medidas. Probada con
  datos simulados; falta la calibración con el láser y el polarímetro reales.

## El método estático

Es el método clásico de **Goldstein, *Polarized Light*, cap. 6** ("Measurement
of the Stokes Polarization Parameters"). Con el haz atravesando primero un
retardador de retardancia φ y después un analizador lineal a ángulo θ:

```
I(θ,φ) = ½ [S₀ + S₁cos2θ + S₂sin2θ·cosφ + S₃sin2θ·sinφ]
```

**El orden importa:** el cuarto de onda va *antes* del polarizador en el camino
del haz — `luz → cuarto de onda → analizador → cámara`. Al revés, el analizador
dejaría pasar luz ya polarizada linealmente y el retardador no tendría
componente circular que convertir: S₃ se volvería invisible.

De esa ecuación salen las cuatro medidas, que el software va pidiendo una por
una indicando cómo poner cada elemento:

| Medida | Cuarto de onda | Analizador | Mide |
|---|---|---|---|
| 1 | fuera | 0° | I₁ = (S₀+S₁)/2 |
| 2 | fuera | 45° | I₂ = (S₀+S₂)/2 |
| 3 | fuera | 90° | I₃ = (S₀−S₁)/2 |
| 4 | puesto, eje rápido a 0° | 45° | I₄ = (S₀ + S₂ cosδ + S₃ sinδ)/2 |

La inversión es directa y exacta, sin ajuste ni mínimos cuadrados:

```
S₀ = I₁ + I₃      S₁ = I₁ − I₃      S₂ = 2I₂ − S₀
S₃ = (2I₄ − S₀ − S₂ cosδ) / sinδ
```

Con un cuarto de onda exacto (δ = 90°) queda la forma de Goldstein, `S₃ = 2I₄ − S₀`.
Con otro δ la cuarta medida lleva también S₂ (sale de poner θ = 45° y φ = δ en la
ecuación de arriba), y se resta. Ignorarlo, es decir usar `S₃ = 2I₄ − S₀` con otro δ,
sesga S₃ en `S₂ cosδ + S₃ (sinδ − 1)`: una lámina de 80° tomada por cuarto de onda hace
que luz lineal a +45° muestre S₃ = 0.17. Si `sinδ = 0` (media onda u onda completa) no hay S₃ y el programa lo rechaza. Con solo las
tres primeras medidas, la cuarta que correspondería a S₃ = 0 es `(S₀ + S₂ cosδ)/2` y no
`(I₁ + I₃)/2`, que solo vale con δ = 90°.

## El método dinámico

También es de **Goldstein, cap. 6** (cuarto de onda rotante). El polarizador queda
**fijo a 0°** y la lámina cuarto de onda gira; el orden del haz es el mismo,
`luz → cuarto de onda → polarizador → cámara`. Con el eje rápido a θ:

```
I(θ) = ½ [A − B·sin2θ + C·cos4θ + D·sin4θ]
S₀ = A − C      S₁ = 2C      S₂ = 2D      S₃ = B
```

Esa es la forma con un cuarto de onda exacto. Para un retardo δ cualquiera se multiplica
polarizador(0°) × retardador(θ, δ) y la primera fila da la modulación general:

```
I(θ) = ½ [ S₀ + S₁(1+cosδ)/2 + S₁(1−cosδ)/2·cos4θ + S₂(1−cosδ)/2·sin4θ − S₃·sinδ·sin2θ ]
```

o sea `A = S₀ + S₁(1+cosδ)/2`, `B = S₃ sinδ`, `C = S₁(1−cosδ)/2`, `D = S₂(1−cosδ)/2`.
El armónico de 4θ lleva (1−cosδ)/2 en lugar de ½, el de 2θ lleva sinδ, y la constante
mezcla S₀ con S₁. Con δ = 90° (cosδ = 0, sinδ = 1) se recupera la forma de arriba.

Al elegirlo se piden cuatro datos:

| Dato | Qué es |
|---|---|
| Número de tomas | cuántas fotos se toman, una por ángulo de la lámina |
| Ángulo inicial | dónde está la lámina en la primera toma |
| Recorrido | cuánto gira la lámina en toda la serie: 360° o 180° |
| Retardo | 90° para un cuarto de onda ideal; el de la lámina a esa longitud de onda si se conoce. Cualquier valor sirve salvo cerca de 0°, 180° y 360° (ver [3.4](#34-lámina-de-retardo-arbitrario-no-solo-90)) |

Con eso el programa calcula el ángulo de cada toma, `inicio + k·recorrido/N`, y
vuelve a contar desde 0 al pasar de 360°: con inicio 350° y 16 tomas pide 350°,
12.5°, 35°, … Después guía toma por toma igual que el método estático.

**No todo número de tomas sirve.** Sobre 360° fallan 4, 6 y 8 (sirven 5, 7 y de 9 en
adelante); sobre 180°, de 5 en adelante. Con 8 tomas de 45°, sin 4θ vale 0 en todas
y S₂ no se puede medir. La pantalla lo comprueba al escribir y sugiere el valor
válido más cercano.

Los Stokes salen por **mínimos cuadrados** sobre todas las tomas: con pasos iguales
da exactamente las sumas de Fourier del libro, y además admite una lámina que no
retarda 90° (cualquier δ conocido). La imagen aparece en cuanto las tomas hechas alcanzan para separar los
cuatro parámetros, y mejora con cada toma.

El panel muestra el **residuo del ajuste**: lo que las fotos se apartan del modelo,
como fracción de S₀. Pasado el 5 % se marca en rojo, porque la luz cambió, algo se
movió o un ángulo quedó muy mal puesto. Dos límites a tener en cuenta:

- Un ángulo corrido unos grados en una sola toma da poco residuo (10° en una de 16
  tomas, 0.4 %): el aviso es para errores gruesos.
- **Un retardo mal supuesto no deja residuo**: la modulación tiene los mismos
  términos y el ajuste cierra, pero los Stokes salen corridos (una lámina de 80°
  tratada como de 90° da S₂ −0.33 en vez de −0.40). Hay que conocer el retardo,
  o calibrar (ver abajo): la calibración lo mide.

Al exportar, el `.npz` guarda además `angulo_qwp_deg` (el ángulo de cada toma) y
`retardo_deg` (el estático también lo guarda, porque S₃ depende de él).

## Retardo arbitrario: ruido y rangos

Con tomas a pasos iguales cada armónico de la modulación se estima con ruido propio e
independiente, y cada parámetro de Stokes hereda el ruido de su armónico dividido por el
coeficiente que lo escala. Frente a δ = 90°:

| Parámetro | Factor de ruido |
|---|---|
| S₃, dinámico | `1/\|sinδ\|` |
| S₃, estático | `√(1 − ⅔cosδ + cos²δ) / \|sinδ\|` (S₃ = (2I₄ − (1−cosδ)(I₁+I₃) − 2cosδ·I₂)/sinδ arrastra el ruido de I₁, I₂ e I₃; no es simétrico respecto de 90°) |
| S₁, S₂, dinámico | `1/(1−cosδ)` |
| S₀ | `√[(1+2k²)/3]`, `k=(1+cosδ)/(1−cosδ)` (S₀ = A − C·k, hereda el ruido de C) |

Se comprueba numéricamente con la pseudoinversa de la matriz del método (norma de cada
fila). Sobre esos factores:

- `AMPLIFICACION_AVISO = 2`: pasado ese ruido el programa avisa. De ahí salen las zonas
  del estático (raíces de `(1+a²)cos²δ − ⅔cosδ + 1 − a² = 0`) → 32.4°…135.3° y
  224.7°…327.6°, y las del dinámico (`|sinδ| ≥ ½`, y además se piden
  `cosδ ≤ 0.40`; el criterio de S₀ es más estricto que el de S₁ y S₂) → 66.3°…150° y
  210°…293.7°. La fórmula de S₀ y la de S₁, S₂ valen con tomas a pasos iguales sobre 360° o
  180°; con ángulos irregulares solo S₁, S₂ y S₃ siguen exactos.
- `AMPLIFICACION_GRAVE = 10`: el aviso pasa a «retardo casi inservible».
- `SENO_MIN = 10⁻³`: con `|sinδ|` menor no hay S₃ y la inversión se rechaza
  (`problema_de_retardo`). Lo mismo hace el dinámico en `problema_de_tomas`.

La **calibración** no necesita δ: W es una matriz libre de 4 columnas. En el estático la
cuarta fila de la W ideal es `g/2·[1, 0, cosδ, sinδ]`, así que el δ real sale de
`atan2(W₃₃, W₃₂)` sin conocer la ganancia `g` (un δ negativo es el eje marcado como
rápido que en realidad es el lento). En el dinámico `parametros_de_lamina` ajusta el
retardo en 0°…180°; un δ mayor que 180° sale como `360° − δ` con el desfase del eje en ±90°.
Los dos modelos de elementos ideales dan el residuo que informa el programa; lo que no
modelan (por ejemplo un polarizador desalineado en el estático) se absorbe en W y sesga un
poco el δ estimado, no la medida calibrada. Medido con W simulada: un polarizador
desalineado no sesga el δ estimado del estático (solo escala la cuarta fila), y un eje de
la lámina desfasado ε lo sesga a segundo orden, ≈ −(2ε)² rad (−0.3° con ε = 2°, −1.8° con
ε = 5°); el residuo del modelo lo delata desde unos 4°.

## Calibración: cómo funciona

Los dos métodos suponen elementos ideales: lámina con el retardo nominal que se escribe
(90° si es un cuarto de onda exacto), ejes en su cero y polarizadores perfectos. La calibración mide cómo responde de verdad el
polarímetro. Cada foto de una serie es una combinación lineal de los Stokes del haz,
`I = W·S`, con una fila de **W** (la *matriz del instrumento*) por foto. Se mandan
estados conocidos, que mide un polarímetro de punto de referencia, y se ajusta W a lo
que ve la cámara. W absorbe el retardo real de la lámina, los desfases de los ejes y
la extinción finita sin modelar ninguno.

**Montaje** (el programa lo dibuja, con los pasos en orden):

```
 He-Ne ─► atenuador ─► P_gen ─► [QWP_gen] ─┊─► QWP ─► P fijo a 0° ─► cámara
 632.8 nm                                   ┊
            GENERADOR DE ESTADOS            ┊       POLARÍMETRO DE IMAGEN
                                 polarímetro de referencia (montura abatible)
```

**Pasos:**
1. **Preparar.** Láser encendido 30–60 min, referencia en 632.8 nm, dark frame,
   sin saturar.
2. **Montar.** Se atenúa antes de P_gen, nunca con los elementos que se calibran.
3. **Ejes comunes.** Pon un polarizador alineado con el polarizador fijo delante de
   la referencia. Su azimut es el *desfase de azimut*. Con P_gen a 0° y QWP_gen a
   +45°, este programa da S₃ > 0. Si la referencia marca lo contrario, activa
   *invertir S3*.
4. **Por cada estado:**
   1. Arma el estado.
   2. Mídelo con la referencia (azimut, elipticidad, DOP).
   3. Retira la referencia.
   4. Toma la serie completa de la cámara.
   5. Escribe la lectura y pulsa **Guardar estado**.

   Si algo sale mal: **Repetir el paso anterior** (la última foto), **Repetir la serie de
   este estado** (desde la primera foto) o **Repetir el estado anterior** (descarta el
   último estado guardado y devuelve su lectura a los campos).
5. **Calcular calibración.**

**Cuántos estados:** H, V, +45, −45, R y L alcanzan. Con solo uno circular hay
ambigüedad: los cuatro lineales viven en un plano y la potencia de cada estado, que
no se conoce, se confunde con la escala del instrumento. El programa no deja
calcular hasta que los estados alcanzan. Con un 7.º estado (elíptico) el informe
trae además **validación cruzada**: cada estado medido con una W ajustada sin él.

**El informe muestra:**
- El error de cada estado en la esfera de Poincaré, sin calibrar y calibrado.
- La validación cruzada.
- **El retardo real de la lámina** (en el dinámico, además los desfases del eje rápido
  y del polarizador), ajustando el modelo de elementos ideales a W. Si el desfase de
  la lámina sale cerca de ±90° (o el retardo del estático sale negativo), el eje
  marcado como rápido es el lento. Si el retardo real cae donde el método rinde mal
  (cerca de 0°, 180° o 360°) el informe lo avisa.

La calibración queda guardada en `%APPDATA%\camara_jafert\calibracion_polarimetro.json`.
Se ofrece (casilla **Usar calibración**) en toda medida con el mismo método y los
mismos ángulos de la lámina. Una W vale solo para esa serie. **Exportar copia...**
guarda el JSON y el informe en texto. Si se mueve algo del polarímetro, hay que
recalibrar.

## Construcción en vivo

La imagen de polarización se recalcula **con cada medida que entra**, no al
final. Desde la tercera ya se puede mostrar la parte lineal (DOLP y azimut); S₃
recién aparece con la cuarta, y hasta entonces el panel avisa que lo que se ve
es parcial.

El mapa en falso color usa la convención habitual: **tono = azimut**,
**saturación = grado de polarización lineal**, **brillo = intensidad S₀**. El
color dice en qué dirección vibra la luz y lo saturado dice cuánta de esa luz
está polarizada.

**Repetir el paso anterior** descarta la última medida y vuelve a pedirla, para cuando
se movió algo o quedó saturada. En la calibración hay además **Repetir la serie de este
estado** (empezar la serie otra vez) y **Repetir el estado anterior** (descartar el último
estado guardado y recuperar su lectura de referencia en los campos).

## Las dos visualizaciones

Sobre la imagen de polarización hay dos botones, que se pueden usar a la vez (el tercero,
**Esfera de Poincaré**, abre su propia ventana: [3.5](#35-esfera-de-poincaré)):

**Elipse por píxel** — al hacer click en un punto de la imagen dibuja la elipse
de polarización de ese píxel: la figura que traza el campo eléctrico. Los
semiejes salen de A²+B² = I_pol junto con B/A = |tan χ|, la inclinación es el
azimut, y una flecha sobre el trazo marca el sentido de giro, que es lo único
que distingue una elipse derecha de su espejo izquierdo. Debajo muestra azimut,
elipticidad, DOP y el nombre del estado.

**Mapa de estados** — en vez del continuo de colores, clasifica cada píxel en un
estado con nombre y lo pinta con su color, con leyenda al pie (los estados que
no aparecen en la imagen van atenuados). Responde directo "¿qué hay acá?" en
lugar de obligar a interpretar un tono:

| | Criterio |
|---|---|
| sin señal | S₀ < 5% del máximo — sin dato, no se inventa |
| sin polarizar | DOP < 0.15 |
| lineal 0/45/90/135 | \|χ\| < 10°, por banda de azimut de ±22.5° |
| elíptica der./izq. | 10° < \|χ\| < 35°, signo de S₃ |
| circular der./izq. | \|χ\| > 35°, signo de S₃ |

Los umbrales son convenciones de lectura, no física: la polarización es un
continuo y los cortes solo sirven para ponerle nombre. Están declarados juntos
al principio del archivo para poder cambiarlos.

## La esfera de Poincaré

Tercera visualización, en su propia ventana (ver [3.5](#35-esfera-de-poincaré)). Todo está
en funciones puras y sin pantalla: `mascara_del_haz` (la región del haz), `estado_promedio`
(Stokes sumados sobre la máscara, con el DOP del promedio, el DOP medio por píxel y la
dispersión), `puntos_en_esfera` (la nube `(S₁,S₂,S₃)/S₀`, submuestreada a 40 000 puntos con
semilla fija) y `vista_poincare` (la imagen). La esfera se dibuja con cv2 sobre una imagen
BGR y no con matplotlib, que pesaría mucho en el `.exe`: proyección ortográfica con azimut y
elevación (`_rotar_esfera`), tres círculos máximos con la cara de atrás más tenue, densidad
con `COLORMAP_INFERNO` y los seis estados rotulados. Parámetros con nombre al principio de
la sección: `FRACCION_HAZ_ESFERA = 0.2`, `MAX_PUNTOS_ESFERA`, `DOP_MIN_DISPERSION = 0.2`.

Los tests simulan un haz gaussiano con ruido gaussiano en cada foto y fondo, lo pasan por la
inversión real y comprueban que la máscara deja fuera el fondo, un píxel caliente y una mota
brillante; que el estado promedio recupera el estado dado (0.01) mientras que promediar
todos los píxeles, fondo incluido, lo pierde; que un haz mitad H mitad V da DOP ≈ 0 en el
promedio y ≈ 1 por píxel; que la dispersión crece con el ruido; que los puntos ruidosos no se
fuerzan a la superficie; y que la proyección pone cada polo donde dice su nombre y el punto
del promedio cae en el píxel que predice la vista.

## Control de sanidad

Un **DOP mayor que 1 es físicamente imposible**. Si aparece, el panel lo avisa
en rojo: significa que las cuatro fotos no corresponden al mismo estado, casi
siempre porque la luz cambió entre tomas, algo se movió, o hubo píxeles
saturados. Es la comprobación que delata un error de montaje antes de que
termine en el informe.

## Exportación

Las fotografías salen en el formato que elija el usuario (`.npy`, `.tiff`,
`.png` o `.jpg`). Los mapas de Stokes van **siempre a `.npz` de float64**, y no
es una preferencia: son ángulos en grados (azimut 0–180, elipticidad ±45) y
cocientes entre −1 y 1. En un PNG de 8 bits un azimut de 47.3° y uno de 47.9°
serían el mismo número, y un DOP de 0.004 sería cero. Se agrega además el falso
color como PNG, para mirar.

El `.npz` trae `S0 S1 S2 S3 DOP DOLP DOCP azimut elipticidad`, todos en
float64 y del tamaño de la imagen.

## Qué está verificado

Los tests (`--self-test`) comprueban la física contra estados de referencia
conocidos, no solo que el código corra: se simulan las cuatro medidas sobre un
estado de Stokes dado y se verifica que la inversión lo recupere. Cubren lineal
horizontal/vertical/±45, circular derecha e izquierda, luz sin polarizar y una
mezcla parcial; que I(θ) se reduzca a la ley de Malus sin retardador; que el
azimut y la elipticidad den los valores de libro; y que los píxeles sin luz no
produzcan `NaN` que contaminen la imagen.

Para un **retardo arbitrario** los tests recuperan todos los estados de referencia en el
estático y en el dinámico con δ = 20°, 37°, 60°, 85°, 90°, 100°, 120°, 150°, 200°, 270°,
−45° y 450° (la cuarta medida se simula con la ecuación de Goldstein, no con la fórmula
que se invierte); comprueban que ignorar δ sesga S₃; que δ = 0°, 180° y 360° se rechazan; que los factores
de ruido de S₃ (estático y dinámico), de S₁, S₂ y de S₀ coinciden con la norma de las filas
de la pseudoinversa; que los rangos útiles son exactamente donde
no hay aviso (barrido de 0° a 360°); y que la calibración estima el δ real del estático y
del dinámico, incluso mayor que 180°.

Para el método dinámico, las tomas se simulan con el **producto de matrices de
Mueller** (polarizador × retardador), no con la fórmula que se invierte. Los tests
comprueban que la convención de signos es la misma que la del estático; que la fila
de Mueller es la modulación de Goldstein; que con pasos iguales el ajuste da las
sumas de Fourier del libro; que todos los estados de referencia se recuperan con
distintos números de tomas, recorridos y ángulos iniciales; los números de tomas que
no sirven; la corrección de un retardo distinto de 90°; y que el residuo crece con un
ángulo mal puesto.

Para la calibración, un polarímetro imperfecto (lámina de 84°, eje corrido 3°,
polarizador a −2°) se arma con el producto de Mueller. Los tests comprueban:
- que W se recupera sin conocer la potencia de cada estado;
- que un estado nuevo, que el modelo ideal sesga varios grados, sale exacto
  calibrado;
- que el retardo y los desfases se estiman;
- que se detectan los conjuntos de estados ambiguos;
- que la convención de S₃ de los pasos es la del programa;
- que una W solo se aplica a la misma serie;
- que repetir el estado anterior saca el último estado de la sesión, devuelve la lectura
  que se había escrito y deja consistentes los estados, las intensidades y los nombres.
- que el residuo no depende de la escala de la W calibrada;
- que el esquema de cada montaje pone la lámina antes del polarizador.
