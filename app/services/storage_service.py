import shutil
import zipfile
from pathlib import Path
from typing import List
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.core.config import settings


class StorageService:
    def create_project_id(self) -> str:
        return str(uuid4())

    def create_project_folders(self, project_id: str) -> dict:
        project_root = settings.PROJECTS_DIR / project_id
        original_dir = project_root / "original"
        source_dir = project_root / "source"
        outputs_dir = project_root / "outputs"

        original_dir.mkdir(parents=True, exist_ok=True)
        source_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)

        return {
            "project_root": project_root,
            "original_dir": original_dir,
            "source_dir": source_dir,
            "outputs_dir": outputs_dir,
        }

    def clean_filename(self, filename: str) -> str:
        if not filename:
            raise HTTPException(status_code=400, detail="Invalid file name.")

        filename = filename.replace("\\", "/")
        parts = [part for part in filename.split("/") if part not in ("", ".", "..")]

        if not parts:
            raise HTTPException(status_code=400, detail="Invalid file path.")

        return "/".join(parts)

    async def save_upload_file(
        self,
        upload_file: UploadFile,
        destination: Path
    ) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)

        with destination.open("wb") as buffer:
            while True:
                chunk = await upload_file.read(1024 * 1024)

                if not chunk:
                    break

                buffer.write(chunk)

        await upload_file.seek(0)
        return destination

    def is_zip_file(self, file_path: Path) -> bool:
        return file_path.suffix.lower() == ".zip"

    def extract_zip_safely(self, zip_path: Path, destination_dir: Path) -> None:
        try:
            with zipfile.ZipFile(zip_path, "r") as zip_ref:
                for member in zip_ref.infolist():
                    member_path = destination_dir / member.filename

                    resolved_destination = destination_dir.resolve()
                    resolved_member = member_path.resolve()

                    if not str(resolved_member).startswith(str(resolved_destination)):
                        raise HTTPException(
                            status_code=400,
                            detail="Unsafe zip file path detected."
                        )

                    if member.is_dir():
                        member_path.mkdir(parents=True, exist_ok=True)
                    else:
                        member_path.parent.mkdir(parents=True, exist_ok=True)

                        with zip_ref.open(member) as source:
                            with member_path.open("wb") as target:
                                shutil.copyfileobj(source, target)

        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Uploaded ZIP is corrupted.")

    async def save_uploaded_files(
        self,
        files: List[UploadFile],
        original_dir: Path,
        source_dir: Path
    ) -> dict:
        if not files:
            raise HTTPException(status_code=400, detail="No files uploaded.")

        if len(files) == 1 and files[0].filename.lower().endswith(".zip"):
            upload_type = "zip"
            original_filename = self.clean_filename(files[0].filename)

            zip_save_path = original_dir / Path(original_filename).name
            await self.save_upload_file(files[0], zip_save_path)

            self.extract_zip_safely(zip_save_path, source_dir)

            return {
                "upload_type": upload_type,
                "original_filename": original_filename,
            }

        upload_type = "files"
        original_filename = None

        for upload_file in files:
            clean_path = self.clean_filename(upload_file.filename)

            original_path = original_dir / clean_path
            source_path = source_dir / clean_path

            await self.save_upload_file(upload_file, original_path)

            source_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original_path, source_path)

        return {
            "upload_type": upload_type,
            "original_filename": original_filename,
        }