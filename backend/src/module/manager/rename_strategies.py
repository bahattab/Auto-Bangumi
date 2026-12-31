"""The host's built-in rename method ``none``: keep the original path.

``pn`` / ``advance`` / ``template`` are provided by the built-in plugin ``rename``
(module/plugins/builtin/rename/).
"""

from ab_sdk.rename import RenameInput

NO_RENAME = "none"


class NoRename:
    def target_name(self, f: RenameInput) -> str:
        return f.media_path
