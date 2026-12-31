# Do not import submodules at package init: module.conf imports module.update.v4 before
# constructing settings, and other submodules depend on module.conf (a cycle).
