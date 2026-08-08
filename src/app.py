#!/usr/bin/env python3
import sys
import os
import re
import json
import math
import urllib.parse
from pathlib import Path
import requests
from qbittorrentapi import Client, LoginFailed
from rich.console import Console
from rich.table import Table
from rich.prompt import Prompt, Confirm

console = Console()

# Configuration paths
CONFIG_DIR = Path.home() / ".config" / "noodle-downloader"
CONFIG_FILE = CONFIG_DIR / "config.json"

STREMIO_API = "https://api.strem.io/api"
CINEMETA_API = "https://v3-cinemeta.strem.io"
TORRENTIO_API = "https://torrentio.strem.fun"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/json"
}

def load_config():
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return None
    return None

def save_config(config_data):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, "w") as f:
            json.dump(config_data, f, indent=2)
        os.chmod(CONFIG_FILE, 0o600)
        console.print("[green]Credentials saved to config file.[/green]")
    except Exception as e:
        console.print(f"[red]Failed to save config:[/red] {e}")

def clear_config():
    if CONFIG_FILE.exists():
        CONFIG_FILE.unlink()
        console.print("[yellow]Saved configuration removed.[/yellow]")

class NoodleDownloader:
    def __init__(self, config):
        self.config = config
        self.auth_key = None
        self.qbit_client = None

    def login_stremio(self):
        console.print("[yellow]Logging in...[/yellow]")
        payload = {
            "type": "login",
            "email": self.config["stremio_email"],
            "password": self.config["stremio_password"]
        }
        try:
            res = requests.post(f"{STREMIO_API}/login", json=payload, headers=HEADERS, timeout=8).json()
            if "result" in res and "authKey" in res["result"]:
                self.auth_key = res["result"]["authKey"]
                console.print("[bold green]Stremio Authenticated![/bold green]")
                return True
            else:
                console.print(f"[bold red]Stremio Login failed:[/bold red] {res}")
                return False
        except Exception as e:
            console.print(f"[bold red]Connection error during auth:[/bold red] {e}")
            return False

    def connect_qbittorrent(self):
        console.print("[yellow]qBit logging in...[/yellow]")
        try:
            qbt = Client(
                host=self.config["qbit_host"],
                port=int(self.config["qbit_port"]),
                username=self.config["qbit_user"],
                password=self.config["qbit_pass"],
                REQUESTS_ARGS={'timeout': 8}
            )
            if hasattr(qbt, 'auth_log_in'):
                qbt.auth_log_in()
            else:
                qbt.auth_login()

            self.qbit_client = qbt
            console.print(f"[bold green]Connected to qBittorrent (v{qbt.app.version})![/bold green]")
            return True
        except LoginFailed:
            console.print("[bold red]qBittorrent Authentication Failed! Check credentials.[/bold red]")
            return False
        except Exception as e:
            console.print(f"[bold red]Could not connect to qBittorrent server:[/bold red] {e}")
            return False

    def get_qbit_categories(self):
        if not self.qbit_client:
            return []
        try:
            cats = self.qbit_client.torrents_categories()
            return list(cats.keys())
        except Exception:
            return []

    def search_catalog(self, query, type_="movie"):
        encoded = urllib.parse.quote(query)
        url = f"{CINEMETA_API}/catalog/{type_}/top/search={encoded}.json"
        try:
            res = requests.get(url, headers=HEADERS, timeout=8).json()
            return res.get("metas", [])
        except Exception as e:
            console.print(f"[bold red]Search error:[/bold red] {e}")
            return []

    def get_series_meta(self, imdb_id):
        url = f"{CINEMETA_API}/meta/series/{imdb_id}.json"
        try:
            res = requests.get(url, headers=HEADERS, timeout=8).json()
            return res.get("meta", {})
        except Exception as e:
            console.print(f"[bold red]Series meta fetch error:[/bold red] {e}")
            return {}

    def get_torrentio_streams(self, media_type, imdb_id, season=1, episode=1):
        if media_type == "movie":
            stream_endpoint = f"{TORRENTIO_API}/stream/movie/{imdb_id}.json"
        else:
            stream_endpoint = f"{TORRENTIO_API}/stream/series/{imdb_id}:{season}:{episode}.json"

        all_streams = []
        try:
            res = requests.get(stream_endpoint, headers=HEADERS, timeout=8)
            if res.status_code == 200:
                data = res.json()
                for s in data.get("streams", []):
                    s["provider"] = s.get("name", "Torrentio").replace("\n", " ")
                    title = s.get("title", "")
                    
                    seeders_match = re.search(r"[👤⚙️]\s*(\d+)", title)
                    s["seeders"] = int(seeders_match.group(1)) if seeders_match else 0

                    full_text = f"{s['provider']} {title}".upper()
                    if "4K" in full_text or "2160P" in full_text:
                        s["quality"] = "4K"
                    elif "1080P" in full_text:
                        s["quality"] = "1080p"
                    elif "720P" in full_text:
                        s["quality"] = "720p"
                    else:
                        s["quality"] = "SD/Other"

                    s["is_hdr"] = "HDR" in full_text or "DV" in full_text or "DOLBY" in full_text
                    all_streams.append(s)
        except Exception as e:
            console.print(f"[bold red]Torrentio fetch error:[/bold red] {e}")

        all_streams.sort(key=lambda x: x["seeders"], reverse=True)
        return all_streams

    def send_to_qbittorrent(self, magnet_or_url, category="movies", quiet=False):
        if not self.qbit_client:
            if not quiet:
                console.print("[red]qBittorrent is not connected.[/red]")
            return False
            
        try:
            res = self.qbit_client.torrents_add(
                urls=magnet_or_url,
                category=category
            )
            res_str = str(res)
            if res == "Ok." or "success_count" in res_str or "Ok" in res_str:
                if not quiet:
                    console.print(f"\n[bold green]SUCCESS: Torrent added to category '{category}'![/bold green]\n")
                return True
            else:
                if not quiet:
                    console.print(f"\n[bold yellow]Server response:[/bold yellow] {res}\n")
                return True
        except Exception as e:
            if not quiet:
                console.print(f"[bold red]Failed to push torrent to server:[/bold red] {e}")
            return False

def prompt_credentials():
    console.print("\n[bold cyan]--- Stremio Setup ---[/bold cyan]")
    stremio_email = Prompt.ask("Enter Stremio Email")
    stremio_password = Prompt.ask("Enter Stremio Password", password=True)

    console.print("\n[bold cyan]--- qBittorrent Server Setup ---[/bold cyan]")
    qbit_host = Prompt.ask("qBittorrent Host/IP", default="127.0.0.1")
    qbit_port = Prompt.ask("qBittorrent Web UI Port", default="8080")
    qbit_user = Prompt.ask("qBittorrent Username", default="admin")
    qbit_pass = Prompt.ask("qBittorrent Password", password=True)

    config = {
        "stremio_email": stremio_email,
        "stremio_password": stremio_password,
        "qbit_host": qbit_host,
        "qbit_port": qbit_port,
        "qbit_user": qbit_user,
        "qbit_pass": qbit_pass
    }

    if Confirm.ask("\nRemember these credentials for future sessions?", default=True):
        save_config(config)

    return config

def select_stream_interactive(app, media_type, selected_item, season=1, episode=1):
    """Handles stream fetching, filtering, and user picking."""
    raw_streams = app.get_torrentio_streams(media_type, selected_item["id"], season, episode)

    if not raw_streams:
        console.print(f"[red]No active streams found for S{season:02d}E{episode:02d}.[/red]")
        return None

    filter_quality = "ALL"
    while True:
        if filter_quality == "4K":
            streams = [s for s in raw_streams if s["quality"] == "4K"]
        elif filter_quality == "1080P":
            streams = [s for s in raw_streams if s["quality"] == "1080p"]
        elif filter_quality == "720P":
            streams = [s for s in raw_streams if s["quality"] == "720p"]
        elif filter_quality == "HDR":
            streams = [s for s in raw_streams if s["is_hdr"]]
        else:
            streams = raw_streams

        if not streams:
            console.print(f"[yellow]No streams matching quality filter '{filter_quality}'. Resetting filter.[/yellow]")
            filter_quality = "ALL"
            streams = raw_streams

        s_page = 0
        s_page_size = 10
        total_streams = len(streams)
        total_s_pages = math.ceil(total_streams / s_page_size)
        chosen_stream = None

        while True:
            s_start = s_page * s_page_size
            s_end = min(s_start + s_page_size, total_streams)
            page_streams = streams[s_start:s_end]

            title_info = f"{selected_item['name']}" + (f" S{season:02d}E{episode:02d}" if media_type == "series" else "")
            stream_table = Table(
                title=f"Streams for {title_info} [Filter: {filter_quality}] (Page {s_page + 1}/{total_s_pages} - Total: {total_streams})"
            )
            stream_table.add_column("#", style="cyan", justify="center")
            stream_table.add_column("Provider", style="bold blue")
            stream_table.add_column("Details", style="white")
            stream_table.add_column("Seeders", style="green", justify="right")

            for idx, s in enumerate(page_streams, start=s_start + 1):
                details = s.get("title", "").replace("\n", " | ")
                stream_table.add_row(str(idx), s["provider"], details[:65] + "...", str(s["seeders"]))

            console.print(stream_table)

            s_opts = []
            if s_page < total_s_pages - 1:
                s_opts.append("'n' next")
            if s_page > 0:
                s_opts.append("'p' prev")
            s_opts.append("'f' change filter")
            s_opts.append("'b' go back")

            s_prompt_msg = f"Enter stream # (1-{total_streams}), " + ", ".join(s_opts)
            user_input = Prompt.ask(s_prompt_msg).strip().lower()

            if user_input == 'n' and s_page < total_s_pages - 1:
                s_page += 1
            elif user_input == 'p' and s_page > 0:
                s_page -= 1
            elif user_input == 'f':
                console.print("\n[cyan]Filter Options:[/cyan] [1] All | [2] 4K / 2160p | [3] 1080p | [4] 720p | [5] HDR / DV")
                f_choice = Prompt.ask("Select Quality Filter", default="1")
                f_map = {"1": "ALL", "2": "4K", "3": "1080P", "4": "720P", "5": "HDR"}
                filter_quality = f_map.get(f_choice, "ALL")
                break
            elif user_input == 'b':
                return None
            elif user_input.isdigit():
                choice_num = int(user_input)
                if 1 <= choice_num <= total_streams:
                    chosen_stream = streams[choice_num - 1]
                    break
                else:
                    console.print(f"[red]Please enter a valid number between 1 and {total_streams}.[/red]")
            else:
                console.print("[red]Invalid input, please try again.[/red]")

        if chosen_stream or user_input == 'b':
            break

    return chosen_stream

def extract_stream_url(stream):
    if "infoHash" in stream:
        return f"magnet:?xt=urn:btih:{stream['infoHash']}"
    elif "url" in stream:
        return stream["url"]
    return None

def main():
    console.print("[bold magenta]============== NOODLE DOWNLOADER ==============[/bold magenta]\n")

    if len(sys.argv) > 1 and sys.argv[1] == "--reset-config":
        clear_config()
        sys.exit(0)

    config = load_config()

    if config:
        console.print("[cyan]Loaded saved credentials.[/cyan]")
        if not Confirm.ask("Use saved login details?", default=True):
            config = prompt_credentials()
    else:
        config = prompt_credentials()

    app = NoodleDownloader(config)

    if not app.login_stremio():
        sys.exit(1)

    if not app.connect_qbittorrent():
        console.print("[yellow]Warning: Continuing without qBittorrent connection.[/yellow]")

    while True:
        console.print("\n[bold yellow]Options:[/bold yellow] [1] Search Movies | [2] Search TV Shows | [q] Quit")
        action = Prompt.ask("Select option", default="1").strip().lower()

        if action == 'q':
            break
        elif action in ['1', '2']:
            media_type = "movie" if action == '1' else "series"
        else:
            console.print("[red]Invalid selection.[/red]")
            continue

        query = Prompt.ask(f"\nEnter {media_type.capitalize()} name to search")
        if not query.strip():
            continue

        results = app.search_catalog(query, type_=media_type)
        if not results:
            console.print(f"[yellow]No {media_type}s found.[/yellow]")
            continue

        # Search Results Pagination
        m_page = 0
        m_page_size = 10
        total_items = len(results)
        total_m_pages = math.ceil(total_items / m_page_size)
        selected_item = None

        while True:
            m_start = m_page * m_page_size
            m_end = min(m_start + m_page_size, total_items)
            page_items = results[m_start:m_end]

            table = Table(title=f"Search Results (Page {m_page + 1}/{total_m_pages} - Total: {total_items})")
            table.add_column("Index", style="cyan", justify="center")
            table.add_column("Title", style="green")
            table.add_column("Year", style="yellow")
            table.add_column("IMDb ID", style="magenta")

            for idx, item in enumerate(page_items, start=m_start + 1):
                year = str(item.get("year") or item.get("releaseInfo") or "N/A")
                table.add_row(str(idx), item.get("name", "Unknown"), year, item.get("id"))

            console.print(table)

            m_opts = []
            if m_page < total_m_pages - 1:
                m_opts.append("'n' for next page")
            if m_page > 0:
                m_opts.append("'p' for prev page")
            m_opts.append("'b' to cancel search")

            m_prompt_msg = f"Select item # (1-{total_items}), " + ", ".join(m_opts)
            user_input = Prompt.ask(m_prompt_msg).strip().lower()

            if user_input == 'n' and m_page < total_m_pages - 1:
                m_page += 1
            elif user_input == 'p' and m_page > 0:
                m_page -= 1
            elif user_input == 'b':
                break
            elif user_input.isdigit():
                choice_num = int(user_input)
                if 1 <= choice_num <= total_items:
                    selected_item = results[choice_num - 1]
                    break
                else:
                    console.print(f"[red]Please enter a valid number between 1 and {total_items}.[/red]")
            else:
                console.print("[red]Invalid input, please try again.[/red]")

        if not selected_item:
            continue

        # Handle TV Show logic
        if media_type == "series":
            console.print(f"\nFetching episode guide for [bold green]{selected_item['name']}[/bold green]...")
            meta = app.get_series_meta(selected_item["id"])
            videos = meta.get("videos", [])
            
            if not videos:
                console.print("[yellow]Could not retrieve episode details.[/yellow]")
                continue

            seasons = sorted(list(set(v.get("season", 1) for v in videos if v.get("season", 1) > 0)))
            season_str = Prompt.ask("Select Season #", default=str(seasons[0]) if seasons else "1")
            season = int(season_str) if season_str.isdigit() else 1

            season_episodes = [v for v in videos if v.get("season") == season]
            season_episodes.sort(key=lambda x: x.get("episode", 1))

            if season_episodes:
                ep_table = Table(title=f"Episodes for {selected_item['name']} - Season {season}")
                ep_table.add_column("Ep #", style="cyan")
                ep_table.add_column("Title", style="green")
                for ep in season_episodes:
                    ep_table.add_row(str(ep.get("episode")), ep.get("title", f"Episode {ep.get('episode')}"))
                console.print(ep_table)

            console.print("\n[bold cyan]Options:[/bold cyan] Select [Ep #], [0] Download FULL Season, or [b] Back")
            ep_input = Prompt.ask("Choice", default="0").strip().lower()

            if ep_input == 'b':
                continue

            # Target category choice
            existing_cats = app.get_qbit_categories()
            if existing_cats:
                console.print(f"\n[cyan]Server Categories:[/cyan] {', '.join(existing_cats)}")
            cat_choice = Prompt.ask("Enter download category", default="tv")

            # --- FULL SEASON BATCH DOWNLOAD ---
            if ep_input == '0':
                console.print(f"\n[bold green]Starting Batch Download for Season {season} ({len(season_episodes)} episodes)...[/bold green]\n")
                added_count = 0
                for ep in season_episodes:
                    ep_num = ep.get("episode", 1)
                    console.print(f"Fetching best stream for S{season:02d}E{ep_num:02d}...", end=" ")
                    ep_streams = app.get_torrentio_streams("series", selected_item["id"], season, ep_num)
                    
                    if ep_streams:
                        top_stream = ep_streams[0]
                        stream_url = extract_stream_url(top_stream)
                        if stream_url and app.send_to_qbittorrent(stream_url, category=cat_choice, quiet=True):
                            console.print(f"[green]✓ Queued! ({top_stream['seeders']} seeds)[/green]")
                            added_count += 1
                        else:
                            console.print("[red]✗ Failed to add[/red]")
                    else:
                        console.print("[yellow]✗ No streams found[/yellow]")

                console.print(f"\n[bold green]Batch complete! Added {added_count}/{len(season_episodes)} episodes to qBittorrent.[/bold green]\n")
                continue

            # --- SINGLE EPISODE DOWNLOAD ---
            elif ep_input.isdigit():
                episode = int(ep_input)
                chosen_stream = select_stream_interactive(app, "series", selected_item, season, episode)
                if chosen_stream:
                    url = extract_stream_url(chosen_stream)
                    if url:
                        app.send_to_qbittorrent(url, category=cat_choice)
                continue

        # Handle Movie logic
        else:
            chosen_stream = select_stream_interactive(app, "movie", selected_item)
            if chosen_stream:
                url = extract_stream_url(chosen_stream)
                if url:
                    existing_cats = app.get_qbit_categories()
                    if existing_cats:
                        console.print(f"\n[cyan]Server Categories:[/cyan] {', '.join(existing_cats)}")
                    cat_choice = Prompt.ask("Enter download category", default="movies")
                    app.send_to_qbittorrent(url, category=cat_choice)

if __name__ == "__main__":
    main()
