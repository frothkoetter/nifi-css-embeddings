"""Load PutCssVector the way NiFi does and the way its UI discovers properties."""

import ast
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSOR_FILE = ROOT / "PutCssVector" / "PutCssVector.py"

REQUIRED_NAMES = (
    "Embeddings Provider",
    "API Key",
    "Azure OpenAI Endpoint",
    "Index Name",
    "Embedding Size",
    "Document ID Field Name",
    "New Index Strategy",
)


def _install_nifi_stub():
    """NiFi 2.11 StandardValidators has no create_long_validator."""

    class PropertyDescriptor:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class PropertyDependency:
        def __init__(self, prop, value):
            self.prop = prop
            self.value = value

    class StandardValidators:
        NON_EMPTY_VALIDATOR = "non-empty"
        URL_VALIDATOR = "url"
        NON_NEGATIVE_INTEGER_VALIDATOR = "non-negative-int"
        POSITIVE_INTEGER_VALIDATOR = "positive-int"

    class ExpressionLanguageScope:
        FLOWFILE_ATTRIBUTES = "flowfile-attributes"

    class FlowFileTransform:
        pass

    class FlowFileTransformResult:
        def __init__(self, relationship=None, contents=None, attributes=None):
            self.relationship = relationship

    def use_case(**kwargs):
        def decorator(cls):
            return cls
        return decorator

    assert not hasattr(StandardValidators, "create_long_validator")

    def install(name, **attrs):
        module = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(module, key, value)
        sys.modules[name] = module
        return module

    install("nifiapi")
    install(
        "nifiapi.properties",
        PropertyDescriptor=PropertyDescriptor,
        PropertyDependency=PropertyDependency,
        StandardValidators=StandardValidators,
        ExpressionLanguageScope=ExpressionLanguageScope,
    )
    install(
        "nifiapi.flowfiletransform",
        FlowFileTransform=FlowFileTransform,
        FlowFileTransformResult=FlowFileTransformResult,
    )
    install("nifiapi.documentation", use_case=use_case)
    return PropertyDescriptor


def _exec_like_nifi(property_descriptor_type):
    spec = importlib.util.spec_from_file_location("PutCssVector_nifi_load", PROCESSOR_FILE)
    module = importlib.util.module_from_spec(spec)
    sys.modules["PutCssVector_nifi_load"] = module
    spec.loader.exec_module(module)
    return module, property_descriptor_type


def _constant_values(node, string_constants):
    """Same resolution NiFi 2.4 ProcessorInspection.get_constant_values uses."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return string_constants.get(node.id)
    if isinstance(node, ast.List):
        return [_constant_values(item, string_constants) for item in node.elts]
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _constant_values(node.left, string_constants)
        right = _constant_values(node.right, string_constants)
        if left and right:
            return left + right
        return left or right
    return None


def _module_string_constants(tree):
    found = {}

    class Visitor(ast.NodeVisitor):
        def visit_Assign(self, node):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found[target.id] = node.value.value
            self.generic_visit(node)

    Visitor().visit(tree)
    return found


def _discovered_properties(source):
    """NiFi 2.4 CollectPropertyDescriptorVisitors, including dependency lookup."""
    tree = ast.parse(source)
    constants = _module_string_constants(tree)
    processor = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "PutCssVector"
    )
    discovered = {}

    class Visitor(ast.NodeVisitor):
        def visit_Assign(self, node):
            call = node.value
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "PropertyDescriptor"
                and call.keywords
            ):
                info = {}
                for keyword in call.keywords:
                    if keyword.arg == "dependencies":
                        resolved = []
                        for dependency in keyword.value.elts:
                            variable_name = dependency.args[0].id
                            parent = discovered[variable_name]
                            values = [
                                _constant_values(arg, constants)
                                for arg in dependency.args[1:]
                            ]
                            resolved.append((parent["name"], values))
                        info["dependencies"] = resolved
                    else:
                        info[keyword.arg] = _constant_values(keyword.value, constants)
                target = node.targets[0]
                variable_name = target.id if isinstance(target, ast.Name) else target.attr
                discovered[variable_name] = info
            self.generic_visit(node)

    Visitor().visit(processor)
    return discovered


def test_nifi_exec_loads_every_property():
    source = PROCESSOR_FILE.read_text()
    assert "create_long_validator" not in source

    saved = {
        name: sys.modules.get(name)
        for name in (
            "nifiapi",
            "nifiapi.properties",
            "nifiapi.flowfiletransform",
            "nifiapi.documentation",
            "PutCssVector_nifi_load",
        )
    }
    try:
        property_descriptor_type = _install_nifi_stub()
        module, descriptor_type = _exec_like_nifi(property_descriptor_type)
    finally:
        for name, previous in saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous

    cls = module.PutCssVector
    assert cls.ProcessorDetails.version == "1.2.6"

    returned = cls().getPropertyDescriptors()
    class_descriptors = [
        value for value in vars(cls).values()
        if isinstance(value, descriptor_type)
    ]
    assert class_descriptors
    assert all(item in class_descriptors for item in returned)
    assert [item.name for item in returned] == [item.name for item in class_descriptors]

    module_descriptors = [
        name for name, value in vars(module).items()
        if isinstance(value, descriptor_type)
    ]
    assert module_descriptors == []

    by_name = {item.name: item for item in returned}
    for name in REQUIRED_NAMES:
        assert name in by_name
    assert by_name["Embedding Size"].default_value == "768"

    discovered = _discovered_properties(source)
    discovered_names = [info["name"] for info in discovered.values()]
    assert discovered_names == [item.name for item in returned]
    for info in discovered.values():
        assert info["name"]
        assert info["description"]
        if "allowable_values" in info:
            assert info["allowable_values"]
            assert None not in info["allowable_values"]
        if "default_value" in info:
            assert info["default_value"]
        for _parent, values in info.get("dependencies") or []:
            assert values
            assert None not in values
