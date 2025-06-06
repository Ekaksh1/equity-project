from pathlib import Path

PROCESS_DATA_FILE_PATH: Path = Path(
    Path().parent.absolute(), "data", "processed_data.xlsx"
).absolute()
