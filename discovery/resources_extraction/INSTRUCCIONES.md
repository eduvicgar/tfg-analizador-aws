# Instrucciones de uso del módulo

## Requisitos

- Python 3.12 o mayor
- La librería `boto3`
- Credenciales de acceso a AWS válidas en `~/.aws/credentials` o como variables de entorno

## Ejecución

El módulo se ejecuta con el siguiente comando:

```bash
python3 discover.py list.json us-east-1
```

Siendo
- `../list.json`: la lista de servicios qué inspeccionará el script
- `us-east-1`: la región o regiones que inspeccionará el script

Una vez finalizada la ejecución (se mostrará "done" en la terminal, junto con el tiempo de ejecución), se generará un fichero denominado `discovery_results.json` con la lista de recursos encontrados.

## Funcionamiento del módulo

### normalize_boto3.py

Este fichero incluye todas las funciones necesarias para extraer la información relevante de las respuestas del SDK de AWS para cada servicio, normalizándolas en un formato JSON común.

Las funciones auxilares definidas son:

- `_context()`: obtiene datos como la cuenta de AWS que se está usando, partición, región y sesión.
- `_client()`: permite instanciar un cliente de boto3 usando la sesión actual.
- `_pages()`: obtiene un iterable de la respuesta de una operación de AWS si ésta se encuentra en distintas páginas.
- `rel()`: define un diccionario para almacenar las relaciones entre recursos. El diccionario contiene el tipo de recurso con el que existe la conexión, un identificador asociado al recurso y la fuente de la información (`"config"` si se obtuvo en la respuesta original, `"code"` si se infirió a partir de código).
- `record()`: organiza todos los datos relevantes extraídos en un formato JSON común.
- `make_arn()`: si la respuesta de un recurso no incluye su ARN, se forma a partir de datos obtenidos del contexto y otra información conocida.
- `lambda_rels()`: a partir de un conjunto de textos que puedan incluir ARNs de funciones Lambda, extrae para cada uno el nombre de la función y devuelve una lista de diccionarios, indicando en cada uno la relación con cada Lambda.
- `lambda_consumers()`: extrae, para servicios como SQS o streams de DynamoDB, las Lambdas suscritas a recursos de dichos servicios y obtiene los diccionarios que definen las relaciones entre los recursos y las Lambdas.
- `_download()`: función usada para descargar el código de una Lambda
- `code_services()`: a partir de expresiones regulares, encuentra definiciones de clientes del SDK de AWS en código y extrae el servicio que especifica
- `code_rels()`: construye diccionarios de relaciones para los servicios encontrados en el código de las Lambdas
- `_destination_rels()`: a partir de un ARN, construye una relación para una Lambda si el ARN es de otra Lambda, una cola o un topic
- `lambda_destinations()`: construye relaciones a partir de servicios que si se conoce su relación a través del listado de Lambdas (SQS, SNS)
- `sqs_url_to_arn()`: convierte la URL de una cola de SQS en su ARN

Luego, se definen los mappers que, a partir de la respuesta original y el contexto, forman la respuesta normalizada. Si es necesario, los mappers llamarán a otras operaciones de AWS para recabar la información necesaria para identificar correctamente tanto los recursos como sus relaciones con otros recursos.

Los mappers siguen la siguiente convención de nombre: *_map\_\<boto3_client\>\_\<operacion\>*. De esta forma, la función `get_mappers()` puede obtener las funciones de mapping de manera sencilla especificando únicamente el cliente y la operación a realizar.

Cabe destacar el caso de la función `_map_ecs_list_tasks()`, usada para descubrir instancias de AWS Fargate. Esta función necesita una llamada previa a otra operación de AWS (list_clusters), ya que si no se especifica el cluster, se listarán únicamente las tareas desplegadas en el cluster "default". Para ello, se ha definido el diccionario `_PER_PARENT`, el cual define las operaciones que requieren una llamada extra a la API de AWS para obtener datos necesarios, así como dicha llamada y el valor que se necesita.

La función principal del script es `call()`. Realiza las siguientes tareas:
- Obtiene la sesión de AWS, y a partir de ella, los datos de contexto.
- Con `get_mapper()`, se obtiene la función que se ha especificado para realizar el descubrimiento de recursos.
- Si esa función necesita una llamada previa a otra operación de AWS (especificadas en el diccionario `_PER_PARENT`), se realiza y más adelante se incluye la información requerida en el contexto.
- Por último, por cada página que se obtenga de la respuesta original, se llama al mapper y se obtiene la respuesta normalizada.

### discover.py

Cuando se inicia el script, la función lee el fichero `list.json` para extraer los servicios que se inspeccionarán, junto con sus respectivos clientes de boto3 y su operación de listado de recursos.

Una vez obtenidos, para cada servicio, se llamará a la función `call()` de `normalize_boto3.py` para obtener la lista de recursos desplegados en el siguiente formato normalizado (un objeto por recurso):

```json
{
    "service": ...,
    "resource_type": ...,
    "resource_id": ...,
    "region": ...,
    "availability_zone": ...,
    "arn": ...,
    "relations": ...
}
```
Siendo
- `service`: el servicio al que pertenece el recurso
- `resource_type`: tipo de recurso dentro del servicio
- `resource_id`: identifidor del recurso dentro del servicio
- `region`: región en la que se encuentra desplegado el recurso
- `availability_zone`: zona de disponibilidad en la que se encuentra el recurso, si aplica
- `arn`: identificador global del recurso en AWS
- `relations`: conexiones con otros recursos

Si existe algún servicio que no dispone de mapper en `normalize_boto3.py`, se devuelve la respuesta original de boto3.

Una vez recorridos todos los servicios, se recogerán todos los objetos JSON generados en un único fichero denominado por defecto `discovery_results.json`.

