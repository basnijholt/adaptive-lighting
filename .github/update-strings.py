"""Update strings.json and en.json from const.py."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import homeassistant.helpers.config_validation as cv
import yaml

sys.path.append(str(Path(__file__).parent.parent))

from custom_components.adaptive_lighting import const

folder = Path("custom_components") / "adaptive_lighting"
strings_fname = folder / "strings.json"
en_fname = folder / "translations" / "en.json"
with strings_fname.open() as f:
    strings = json.load(f)


# Set "options"
data = {}
data_description = {}
for k, _, typ in const.VALIDATION_TUPLES:
    desc = const.DOCS[k]
    if len(desc) > 40 and typ not in (bool, cv.entity_ids):
        data[k] = k
        data_description[k] = desc
    else:
        data[k] = f"{k}: {desc}"
options_step = strings["options"]["step"]["init"]
sections = {
    section: {"name": title} for section, (title, _) in const.OPTION_SECTIONS.items()
}
sections["misc"].update(
    description="Additional settings for fine-tuning Adaptive Lighting.",
)
for key, values in (("data", data), ("data_description", data_description)):
    options_step[key], grouped = const.partition_options(values)
    for section, fields in grouped.items():
        sections[section][key] = fields
options_step["sections"] = sections

# Set "services"
services_filename = Path("custom_components") / "adaptive_lighting" / "services.yaml"
with open(services_filename) as f:  # noqa: PTH123
    services = yaml.safe_load(f)
services_json = {}
for service_name, dct in services.items():
    services_json[service_name] = {
        "name": service_name,
        "description": dct["description"],
        "fields": {},
    }
    for field_name, field in dct["fields"].items():
        services_json[service_name]["fields"][field_name] = {
            "description": field["description"],
            "name": field_name,
        }
strings["services"] = services_json

# Write changes to strings.json
with strings_fname.open("w") as f:
    json.dump(strings, f, indent=2, ensure_ascii=False)
    f.write("\n")

# Sync changes from strings.json to en.json
with en_fname.open() as f:
    en = json.load(f)

en["config"]["step"]["user"] = strings["config"]["step"]["user"]
en["options"]["step"]["init"] = deepcopy(options_step)
en["services"] = services_json
en["entity"] = strings["entity"]

with en_fname.open("w") as f:
    json.dump(en, f, indent=2, ensure_ascii=False)
    f.write("\n")
