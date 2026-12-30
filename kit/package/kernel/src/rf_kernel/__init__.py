""
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import LazyLoader, module_from_spec, spec_from_loader
from pathlib import Path


class _ValuesLoader(SourceFileLoader):
    """A timestamp-valid .pyc can still predate a same-size source edit."""

    def exec_module(self, module):
        import hashlib
        source = self.get_data(self.path)
        digest = hashlib.sha256(source).hexdigest()
        exec(compile(source, self.path, "exec", dont_inherit=True), vars(module))
        module._source_digest = digest
        # Capture the entry points here, before a reload or assignment can
        # change what a later import of native would find on the module.
        self.module = module
        self.bindings = {
            "kernel/storage/keep_value.rule.json": module.keep_value,
            "kernel/storage/read_value.rule.json": module.read_value,
            "kernel/runtime/record_step_value.rule.json": module.record_step_value,
            "kernel/runtime/resolve_step_value.rule.json": module.resolve_step_value,
        }


# Register the one bound module before either the runtime or native bindings
# can import it. Clients and isolated method workers need not load its code.
_loader = _ValuesLoader(__name__ + ".values", str(Path(__file__).with_name("values.py")))
_spec = spec_from_loader(_loader.name, _loader)
_spec.loader = LazyLoader(_loader)
values = sys.modules[_spec.name] = module_from_spec(_spec)
_spec.loader.exec_module(values)
