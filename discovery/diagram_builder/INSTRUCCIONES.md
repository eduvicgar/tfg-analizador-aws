# Instrucciones de uso del módulo

## Requisitos

- Python 3.12 o mayor
- [Graphviz](https://graphviz.org/) instalado en el equipo
- La librería `diagrams`


## Ejecución

El módulo se ejecuta con el siguiente comando:

```bash
python3 diagram_builder.py discovery_results.json diagram
```

Siendo
- `discovery_results.json`: la lista de recursos descubiertos por `discover.py`
- `diagram`: el nombre de la imagen que se generará

Una vez finalizada la ejecución, se generará un fichero denominado `diagram.png` con la imagen del diagrama de infraestructura.

## Funcionamiento del módulo

### resource.py
Este script define dos clases:
- `Resource` (dataclass): almacena en un objeto cada recurso descubierto en `discovery_results.json`.
- `Relation` (hereda de `NamedTuple`): convierte en tuplas nombradas las relaciones entre recursos, siguiendo la siguiente estructura: `(tipo, id_destino, source)`

Dentro de `Resource` se define el método de clase `from_dict`, que asigna a cada atributo del objeto su valor correspondiente según el JSON del recurso proporcionado.

También, se definen las siguientes funciones auxiliares:
- `infer_sg_links()`: las relaciones de los grupos de seguridad pueden incluir una relación de tipo `ingress_from_security_group`, la cual indica otros grupos de seguridad que pueden acceder a ese. Usando esta función, se infieren relaciones entre recursos si sus grupos de seguridad permiten conexiones.
- `expand_wildcards()`: las relaciones que se infieren a través del código de una Lambda no incluyen hacia qué recursos en concreto se dirigen (se denota con el valor `"*"`). Esto se ha decidido por simplicidad, ya que inferir el identificador del recurso no es trivial, requiere de una inspección mucho más exhaustiva del código y varía con cada servicio. Con lo cual, y debido a que en un diagrama de infraestructura, por lo general, basta con conocer los servicios conectados, se decidió adoptar esta decisión de diseño. Una vez conocido esto, esta función se encarga de convertir las relaciones "comodín" a objetos `Relation` apuntando hacia los IDs de los recursos que tenga el servicio con la relación comodín. De esta forma, la relación se representará en el diagrama.

Por último, la función principal del script es `load_resources()`, que carga el JSON indicado y crea una lista de objetos `Resource` y `Relation`, aplicando además las dos funciones auxiliares.

### resource_mapping.py
Este script define un diccionario y una función:
- El diccionario establece las correspondencias entre las denominaciones de los recursos en el JSON de descubrimiento y la clase que le representa en la librería `diagrams`.
- La función `node_class()` se encarga de, dado un objeto `Resource` y mediante el uso del diccionario definido, obtiene la clase que le representa en `diagrams`.

### diagram_builder.py
Este script se encarga de construir un diagrama a partir de un JSON de recursos normalizado, se compone de las siguientes funciones:
- `build_index()`: construye un índice de recursos por ID y por tipo.
- `resolve()`: dado un recurso y el índice de recursos, devuelve las relaciones que tiene dicho recurso como objetos `Relation` si se encuentra en el índice.
- `group_by_parent()`: dado una lista de recursos y el índice, agrupa cada recurso dentro de su subred correspondiente. Si un recurso se encuentra en 2 subredes o más, se asigna a la VPC. Si no tiene VPC, se asigna dentro de la región.
- `create_group_nodes()`: para evitar diagramas sobrecargados, todos los recursos de un mismo servicio en un cluster se agrupan en el mismo nodo a la hora de representarse en el diagrama (por ejemplo, si hay 9 Lambdas, se representa en un único nodo con el nombre "Lambda ×9").
- `render_nodes()`: se crean todos los nodos en el diagrama, siguiendo la jerarquía VPC > subred. 
- `render_edges()`: se crean las aristas que representan las relaciones entre servicios, omitiendo las que se representan con clusters, como VPC o subredes. Si la relación proviene de la configuración del recurso, se muestra con una línea sólida, mientras que si se ha inferido por el código de Lambda o los permisos de grupos de seguridad, se muestra con una línea discontinua.

La función principal es `main()`, que se encarga de:
- Cargar la lista de recursos y construir el índice.
- Formar el diagrama e incluir los servicios que lo componen con `render_nodes()`, junto con sus relaciones, con `render_edges()`