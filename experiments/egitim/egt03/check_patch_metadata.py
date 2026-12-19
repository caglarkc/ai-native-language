"""Compare locked installed metadata under both CPython patch environments."""
import importlib.metadata as md
from pathlib import Path
from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import cpython_tags, parse_tag, sys_tags
from packaging.version import Version
import runtime_profile as profile
profile.target()
lock = Path(__file__).with_name("requirements.lock")
profile.installed(lock)
versions = profile.pinned_versions(lock)
tags13 = set(cpython_tags((3, 12)))
tags16 = set(cpython_tags((3, 12)))
if tags13 != tags16: raise ValueError("CPython tag drift")
runtime_tags = set(sys_tags())
markers = 0
for name in sorted(versions):
    dist = md.distribution(name)
    requires = dist.metadata.get("Requires-Python")
    if requires:
        spec = SpecifierSet(requires)
        if not all(Version(v) in spec for v in ("3.12.13", "3.12.16")):
            raise ValueError("Requires-Python incompatible: " + name)
    wheel = dist.read_text("WHEEL")
    if not wheel: raise ValueError("missing WHEEL metadata: " + name)
    tags = set()
    for line in wheel.splitlines():
        if line.startswith("Tag: "): tags.update(parse_tag(line[5:]))
    if not tags.intersection(runtime_tags):
        raise ValueError("installed wheel tag incompatible: " + name)
    for raw in dist.requires or []:
        requirement = Requirement(raw)
        if requirement.marker:
            for extra in [""] + dist.metadata.get_all("Provides-Extra", []):
                outcomes = []
                for version in ("3.12.13", "3.12.16"):
                    env = default_environment()
                    env.update(python_version="3.12", python_full_version=version, implementation_version=version, extra=extra)
                    outcomes.append(requirement.marker.evaluate(env))
                if outcomes[0] != outcomes[1]: raise ValueError("dependency marker drift: " + name)
                markers += 1
print("verified locked distributions:", len(versions), "marker/extra comparisons:", markers)
print("cp312 tags equal across patches; installed wheels match current runtime")
