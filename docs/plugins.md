# Writing a plugin
Create `plugins/<name>/manifest.yaml` and an adapter implementing the five methods of
`PluginAdapter` (diagnose, propose, execute, verify, revert) plus `fingerprint`. Register it in
the registry. No change to `core/` is needed. The framework supplies the approval gates.
