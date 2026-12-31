# TFG Analizador AWS

Esta herramienta se ha realizado para el Trabajo de Fin de Grado «Análisis de Infraestructuras Cloud en AWS mediante Monitorización y Visualización de Datos». Tiene como objetivo realizar un análisis general de una infraestructura desplegada en AWS, permitiendo estudiar la composición y estructura de la infraestructura, así como el rendimiento de sus recursos y la seguridad de la configuración de estos, acabarcando los servicios de AWS más habituales.

## Funcionalidades
- Descubrimiento automático de recursos de AWS.
- Inspección de estado y configuración de los recursos.
- Generación automática del diagrama de infraestructura.
- Análisis estructural y de dependencias mediante grafos.
- Análisis de rendimiento y pronóstico de métricas.
- Análisis de seguridad.

## Arquitectura y funcionamiento
El funcionamiento de la herramienta se divide en dos fases: 

La primera fase se corresponde con el descubrimiento de la infraestructura. Mediante la conexión a AWS a partir de su SDK de Python, se recoge toda la información necesaria de la infraestructura, la cual se almacena en dos ficheros JSON: `discovery_results_<cuenta>.json`, que lista los recursos detectados, y `inspection_results_<cuenta>.json`, que detalla la configuración de cada recurso. De manera adicional, es posible generar `cloudwatch_metrics_<cuenta>.json`, que contiene las métricas más relevantes de determinados tipos de recursos. A continuación se incluye el diagrama del flujo de funcionamiento de esta fase.

![](imgs/diagrama_fase_1.png)

La segunda fase se corresponde con el análisis de la infraestructura descubierta. Es posible realizar tres tipos de análisis: uno estructural, que permite identificar posibles problemas relacionados con la tolerancia a fallos de la infraestructura; uno de rendimiento, que muestra métricas individuales de determinados recursos, pudiendo pronosticar sus valores, y un análisis de seguridad, que muestra configuraciones que comprometen la seguridad/fiabilidad de la infraestructura. Esta fase se puede realizar en diferido, es decir, una vez descubierta la infraestructura, el análisis se puede hacer en cualquier momento. A continuación se incluye un diagrama que describe el funcionamiento de esta fase:

![](imgs/diagrama_fase_2.png)

En el repositorio, los scripts relacionados con la primera fase se encuentran en `/discovery` y los relacionados con la segunda fase en `/analysis`. También, en `/dashboard` se encuentra el código de la interfaz gráfica de la herramienta y en `/metrics_snapshots` las capturas de métricas realizadas.

## Requisitos e instrucciones de uso
La herramienta se ha desarrollado en Python 3.12, por lo que se recomienda el uso de esa versión, siendo posible que existan incompatibilidades en versiones anteriores. Los paquetes necesarios se encuentran en `requirements.txt`.

Para ejecutar la herramienta, se necesita además:
- [Graphviz](https://graphviz.org/) instalado en el equipo.
- [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) instalado en el equipo.
- Credenciales de acceso a AWS válidas en `~/.aws/credentials` o como variables de entorno

Los pasos para crear el entorno necesario para ejecutar la herramienta son:

### 1. Clonar el repositorio

```bash
git clone https://github.com/eduvicgar/tfg-analizador-aws.git
cd tfg-analizador-aws
```

### 2. Crear un entorno virtual

Se recomienda utilizar un entorno virtual para aislar las dependencias del proyecto.

**PowerShell (Windows)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Bash**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Instalar las dependencias de Python

Con el entorno virtual activado, se deben ejecutar los siguientes comandos desde la raíz del proyecto.

```bash
python3 -m pip install --upgrade pip
# Instalación previa de PyTorch para CPU (dependencia de Chronos-3)
# para evitar la descarga de paquetes de NVIDIA CUDA.
python3 -m pip install "torch>=2.7,<3" --index-url https://download.pytorch.org/whl/cpu
python3 -m pip install -r requirements.txt
```

### 4. Ejecución

Una vez instaladas las dependencias y configuradas las credenciales de AWS, ejecutar el siguiente comando desde la raíz del proyecto con el entorno virtual activado.

```bash
python3 -m streamlit run dashboard/app.py
```

La herramienta se abrirá automáticamente en el navegador predeterminado. También se puede acceder manualmente a través de [http://localhost:8501](http://localhost:8501).

Toda la interacción con la herramienta se realiza a través del dashboard.

Para detener la aplicación, pulsar `Ctrl + C` en la terminal desde la que se ha iniciado.
