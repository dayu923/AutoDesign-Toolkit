"""Install the complete local release into a project without replacing any Skill."""
import argparse
from pathlib import Path
from zipfile import ZipFile

from release import ROOT, build

parser = argparse.ArgumentParser()
parser.add_argument("--project", type=Path, default=Path("."))
parser.add_argument("--dry-run", action="store_true")
args = parser.parse_args()
dest = args.project.resolve() / ".agents/skills/auto-design"
if (
    dest.exists()
    or dest.is_symlink()
    or dest.parent.is_symlink()
    or dest.parent.parent.is_symlink()
):
    raise SystemExit("Refusing to overwrite or follow symlink")
print(dest)
if not args.dry_run:
    with ZipFile(build(ROOT)) as package:
        dest.mkdir(parents=True)
        package.extractall(dest)
