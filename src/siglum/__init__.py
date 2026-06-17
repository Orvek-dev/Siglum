__all__ = ["SiglumAgent", "__version__"]
__version__ = "1.0.0a15"


def __getattr__(name: str) -> object:
    if name == "SiglumAgent":
        from siglum.library_runtime import SiglumAgent

        return SiglumAgent
    raise AttributeError(name)
