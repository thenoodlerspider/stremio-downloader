A lightweight CLI tool written in Python that allows you to search for movies on Stremio, fetch active streams ranked by seeder count via Torrentio, and push the selected magnet directly to a remote or local qBittorrent server.

---

## Features

- **Stremio Integration:** Authenticate against Stremio and resolve movie metadata via Cinemeta catalog.
- **Torrentio Stream Aggregation:** Fetches available torrent streams and ranks options by seeder count.
- **Remote qBittorrent Pushing:** Direct Web UI API integration to push magnets to your media server queue.
- **Credential Management:** Option to securely save login details locally (`~/.config/noodle-downloader/config.json`).
- **Interactive CLI:** Built with `rich` for clean, formatted tables and prompts.

---

## Prerequisites

- **Python 3.8+**
- **qBittorrent** with Web UI enabled on your local machine or remote media server.

---

## Installation

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/your-username/noodle-downloader.git](https://github.com/your-username/noodle-downloader.git)
   cd noodle-downloader
2.

	pip install -r requirements.txt

3.

	python3 src/app.py
