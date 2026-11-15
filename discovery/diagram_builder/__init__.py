def diagram_builder(input_path="discovery_results.json", output_name="infra") -> None:
    from .diagram_builder import main

    main(input_path, output_name)
