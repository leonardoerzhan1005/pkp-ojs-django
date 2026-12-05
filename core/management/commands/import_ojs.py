"""python manage.py import_ojs <dump.sql[.gz]> [--files-dir DIR] [--public-dir DIR] [--journal PATH] [--replace]

Imports one OJS 3.x journal from a mysqldump: journal settings, users (bcrypt passwords
keep working), user groups, sections, genres, issues, submissions, publications, authors,
files, galleys, review rounds/assignments/comments, decisions, discussions, announcements.

--files-dir   OJS files_dir (config.inc.php); files that are not there are recorded but not copied
--public-dir  OJS public_files_dir; homepage image, logo, issue and article covers
"""
from django.core.management.base import BaseCommand, CommandError

from core.ojs_import.importer import OJSImporter


class Command(BaseCommand):
    help = "Import an OJS 3.x journal from a MySQL dump"

    def add_arguments(self, parser):
        parser.add_argument("dump")
        parser.add_argument("--files-dir")
        parser.add_argument("--public-dir")
        parser.add_argument("--journal", help="Journal path, when the dump has several journals")
        parser.add_argument("--replace", action="store_true", help="Delete the journal with the same path first")

    def handle(self, dump, files_dir=None, public_dir=None, journal=None, replace=False, **opts):
        importer = OJSImporter(dump, files_dir=files_dir, public_dir=public_dir, journal_path=journal, replace=replace, stdout=self.stdout)
        try:
            j = importer.run()
        except ValueError as e:
            raise CommandError(str(e))
        for k, v in importer.stats.items():
            self.stdout.write(f"  {k}: {v}")
        if importer.missing_files:
            self.stdout.write(f"  files not found in --files-dir (recorded, not copied): {importer.missing_files}")
        self.stdout.write(self.style.SUCCESS(f"Imported journal /{j.path}/"))
