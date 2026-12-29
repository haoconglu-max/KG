import os

queue = []
current_idx = -1


def set_files(file_paths):
    global queue, current_idx
    queue = list(file_paths)
    current_idx = 0 if queue else -1
    return current_path()


def current_path():
    if 0 <= current_idx < len(queue):
        return queue[current_idx]
    return None


def next_track():
    global current_idx
    if current_idx + 1 < len(queue):
        current_idx += 1
        return queue[current_idx]
    return None


def prev_track():
    global current_idx
    if current_idx - 1 >= 0:
        current_idx -= 1
        return queue[current_idx]
    return None


def status_text():
    if not queue:
        return "NO TRACK LOADED — CLICK 'OPEN WAV/MP3'"
    name = os.path.basename(queue[current_idx])
    return f"▶ [{current_idx + 1}/{len(queue)}] {name}"
