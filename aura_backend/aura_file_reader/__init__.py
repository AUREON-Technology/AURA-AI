"""The file reader service (ADR-096): opens the files people add to AURA, away from the server that
answers their chats.

It reads with the same module the gateway does (``aura_core/tasks/intake.py``) and adds the programs
that module has no place for: LibreOffice, ffmpeg, Whisper, Tesseract and libarchive. Each file is
opened in a process of its own with no network, no keys and a folder that is deleted after it.

* ``app.py``      the small private web service the gateway calls;
* ``jobs.py``     runs one closed process for each file and stops it at a limit;
* ``worker.py``   that process;
* ``programs.py`` what opens each type;
* ``limits.py``   every limit in one place.
"""
