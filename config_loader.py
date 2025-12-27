import yaml


def load_config(path):
    with open(path, "r", encoding="ascii") as f:
        cfg = yaml.safe_load(f) or {}

    if "mqtt" not in cfg:
        raise ValueError("mqtt config is required")

    return cfg
