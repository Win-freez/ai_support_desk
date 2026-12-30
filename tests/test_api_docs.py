from src.main import create_app


def test_openapi_documents_routes_and_errors() -> None:
    paths = create_app().openapi()["paths"]

    for path, operations in paths.items():
        for method, operation in operations.items():
            label = f"{method.upper()} {path}"
            assert operation.get("summary"), label
            assert operation.get("description"), label
            for parameter in operation.get("parameters", []):
                assert parameter.get("description"), (label, parameter["name"])
            responses = operation["responses"]
            for code, response in responses.items():
                if code.startswith("2"):
                    assert response["description"] != "Successful Response", label
            if path.startswith("/v1/chats"):
                assert "401" in responses, label
            if "{id_chat}" in path:
                assert "404" in responses, label

    send = paths["/v1/chats/{id_chat}/messages"]["post"]["responses"]
    assert {"202", "409", "413", "422"} <= send.keys()
    assert "409" in paths["/v1/chats/{id_chat}/retry"]["post"]["responses"]
    assert "503" in paths["/healthcheck"]["get"]["responses"]


def test_schemas_message_use_project_field_names() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    assert "id_message_external" in schemas["BodyRequestMessageCreate"]["properties"]
    assert "datetime_updated" in schemas["ResponseChat"]["properties"]
    fields = schemas["ResponseMessage"]["properties"]
    assert {
        "id_chat",
        "id_message_external",
        "count_tokens",
        "datetime_created",
    } <= fields.keys()
    assert all(field.get("description") for field in fields.values())
