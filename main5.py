import os
import re
import time
import threading
import csv
import math
import uuid
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import urlparse
import tkinter as tk
from tkinter import messagebox
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

class YouTubeTimeEstimatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("YouTube Time Estimator (Save four transition images / 51 seconds)")
        self.root.geometry("500x470")

        self.running = False
        self.finish_ready = False
        self.target_time = None
        self.reload_time = None
        self.count = 0
        self.max_count = 180
        self.finish_ready = False
        self.estimate_precision = None
        self.estimated_post_time = None
        self.check_deadline = None
        self.extension_started = False
        self.latest_relative_text = ""
        self.fixed_hours = None
        self.driver = None
        self.thread = None
        self.capture_lock = threading.Lock()
        self.output_dir = None
        self.observations_file = None
        self.estimate_file = None
        self.current_url = None

        self.screenshot_dir = os.path.join(os.path.dirname(__file__), "screenshots")
        self.log_file = os.path.join(os.path.dirname(__file__), "log.txt")
        os.makedirs(self.screenshot_dir, exist_ok=True)

        self.setup_ui()
        self.update_ui_loop()

    def setup_ui(self):
        # URL Input
        tk.Label(self.root, text="YouTube URL:", font=("Arial", 10, "bold")).pack(pady=(10, 0))
        self.url_var = tk.StringVar()
        tk.Entry(self.root, textvariable=self.url_var, width=50).pack(pady=5)

        duration_frame = tk.Frame(self.root)
        duration_frame.pack(pady=5)
        self.fixed_duration_var = tk.BooleanVar(value=False)
        self.duration_hours_var = tk.StringVar(value="1")
        self.duration_check = tk.Checkbutton(
            duration_frame, text="指定時間だけ実行", variable=self.fixed_duration_var,
            command=self.update_duration_controls)
        self.duration_check.pack(side="left")
        self.duration_entry = tk.Entry(duration_frame, textvariable=self.duration_hours_var, width=7)
        self.duration_entry.pack(side="left")
        tk.Label(duration_frame, text="時間（例: 1、2、0.5）").pack(side="left")
        self.update_duration_controls()

        # Start/Stop Button
        self.btn_start = tk.Button(self.root, text="開始", font=("Arial", 12, "bold"), bg="#4CAF50", fg="white", command=self.toggle_process)
        self.btn_start.pack(pady=10)

        # Info Labels
        frame = tk.Frame(self.root)
        frame.pack(pady=10, fill="x", padx=20)

        tk.Label(frame, text="現在時刻:", font=("Arial", 10)).grid(row=0, column=0, sticky="e", pady=5)
        self.lbl_now = tk.Label(frame, text="--:--:--", font=("Arial", 12, "bold"))
        self.lbl_now.grid(row=0, column=1, sticky="w", pady=5)

        tk.Label(frame, text="次回リロード予定:", font=("Arial", 10)).grid(row=1, column=0, sticky="e", pady=5)
        self.lbl_reload = tk.Label(frame, text="--:--:--", font=("Arial", 12, "bold"), fg="blue")
        self.lbl_reload.grid(row=1, column=1, sticky="w", pady=5)

        tk.Label(frame, text="次回撮影予定:", font=("Arial", 10)).grid(row=2, column=0, sticky="e", pady=5)
        self.lbl_target = tk.Label(frame, text="--:--:--", font=("Arial", 12, "bold"), fg="red")
        self.lbl_target.grid(row=2, column=1, sticky="w", pady=5)

        tk.Label(frame, text="実行回数:", font=("Arial", 10)).grid(row=3, column=0, sticky="e", pady=5)
        self.lbl_count = tk.Label(
            frame, text="0 回", font=("Arial", 12, "bold")
        )
        self.lbl_count.grid(row=3, column=1, sticky="w", pady=5)

        self.lbl_status = tk.Label(self.root, text="待機中...", font=("Arial", 10))
        self.lbl_status.pack(pady=10)

    def log(self, message):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        msg = f"[{timestamp}] {message}"
        print(msg)
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception as e:
            print(f"Log write error: {e}")

    def update_ui_loop(self):
        # Update current time
        now = datetime.now()
        self.lbl_now.config(text=now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-4])

        # Update target/reload times
        if self.reload_time:
            self.lbl_reload.config(text=self.reload_time.strftime("%H:%M:%S"))
        else:
            self.lbl_reload.config(text="--:--:--")

        if self.target_time:
            self.lbl_target.config(text=self.target_time.strftime("%H:%M:%S"))
        else:
            self.lbl_target.config(text="--:--:--")

        # Update count
        self.lbl_count.config(text=f"{self.count} 回")

        # Loop every 50ms
        self.root.after(50, self.update_ui_loop)

    def toggle_process(self):
        if self.running:
            self.stop_process()
        else:
            self.start_process()

    def update_duration_controls(self):
        self.duration_check.config(state="disabled" if self.running else "normal")
        enabled = not self.running and self.fixed_duration_var.get()
        self.duration_entry.config(state="normal" if enabled else "disabled")

    @staticmethod
    def parse_duration_hours(text):
        hours = float(text.strip())
        if not math.isfinite(hours) or hours <= 0:
            raise ValueError("時間は0より大きい数値を入力してください。")
        # datetimeで表せない値や、小さすぎて0秒になる入力も拒否する。
        duration = timedelta(hours=hours)
        if duration.total_seconds() <= 0:
            raise ValueError("指定時間が短すぎます。")
        datetime.now() + duration
        return hours

    @staticmethod
    def normalize_url(value):
        url = value.strip()
        if not url or any(char.isspace() for char in url):
            raise ValueError("URLを入力してください。URL内に空白は使用できません。")
        if url.startswith("//"):
            url = "https:" + url
        elif "://" not in url:
            url = "https://" + url
        parsed = urlparse(url)
        if (parsed.scheme.lower() not in ("http", "https") or not parsed.hostname
                or "." not in parsed.hostname or parsed.username or parsed.password):
            raise ValueError("有効なhttp/httpsのURLを入力してください。")
        # 不正なポート指定は開始前に検出する。
        parsed.port
        return url

    def start_process(self):
        try:
            url = self.normalize_url(self.url_var.get())
        except ValueError as error:
            messagebox.showerror("エラー", str(error))
            return
        self.url_var.set(url)

        if self.thread and self.thread.is_alive():
            messagebox.showinfo("待機", "前の処理が終了するまでお待ちください。")
            return
        self.finish_ready = False
        self.estimate_precision = None
        self.estimated_post_time = None
        self.check_deadline = None
        self.extension_started = False
        self.latest_relative_text = ""
        self.fixed_hours = None
        if self.fixed_duration_var.get():
            try:
                self.fixed_hours = self.parse_duration_hours(self.duration_hours_var.get())
            except (ValueError, OverflowError):
                messagebox.showerror("エラー", "実行時間に0より大きい有効な数値を入力してください（例: 1、2、0.5）。")
                return
        self.max_count = 180
        self.running = True
        self.update_duration_controls()
        self.count = 0
        self.btn_start.config(text="停止", bg="#F44336")
        self.lbl_status.config(text="実行中...")
        mode = f"指定時間: {self.fixed_hours:g}時間" if self.fixed_hours is not None else "自動延長（51秒判定）"
        self.log(f"プロセス開始: URL={url}, {mode}")

        self.thread = threading.Thread(target=self.process_loop, args=(url,), daemon=True)
        self.thread.start()

    def stop_process(self):
        self.running = False
        self.update_duration_controls()
        self.btn_start.config(text="開始", bg="#4CAF50", state="normal")
        self.lbl_status.config(text="待機中...")
        self.target_time = None
        self.reload_time = None
        self.log("プロセス停止")

    def get_next_times(self, now: datetime):
        # 毎分55秒、次の分の00秒、05秒の順で撮影する
        current_minute = now.replace(second=0, microsecond=0)
        candidates = (
            current_minute.replace(second=5),
            current_minute.replace(second=55),
            current_minute + timedelta(minutes=1),
        )
        target = next(candidate for candidate in candidates if candidate > now)

        # リロード時刻はターゲットの4秒前
        reload_time = target - timedelta(seconds=4)
        return target, reload_time

    def get_output_key(self, url):
        """Return a stable, filesystem-safe key for the supplied URL."""
        path_parts = [part for part in urlparse(url).path.split("/") if part]
        resource_id = path_parts[-1] if path_parts else url
        suffix = resource_id[-10:] if len(resource_id) >= 10 else resource_id
        return re.sub(r'[\\/:*?"<>|]', "_", suffix) or "unknown"

    def prepare_output_directory(self, url):
        output_key = self.get_output_key(url)
        # 実行ごとに分離し、既存版や以前の画像を削除対象にしない。
        self.output_dir = os.path.join(self.screenshot_dir, output_key,
                                       "main5_" + datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8])
        self.session_images = set()
        self.observations_file = os.path.join(self.output_dir, "observations.tsv")
        self.estimate_file = os.path.join(
            self.output_dir, "estimated_post_time.txt"
        )
        self.current_url = url
        os.makedirs(self.output_dir, exist_ok=True)
        return output_key

    def extract_relative_time(self):
        """Read YouTube's displayed relative time directly from the page DOM."""
        selectors = (
            "ytd-backstage-post-renderer #published-time-text",
            "yt-formatted-string#published-time-text",
            "#published-time-text",
        )
        for selector in selectors:
            for element in self.driver.find_elements(By.CSS_SELECTOR, selector):
                text = " ".join(element.text.split())
                if self.parse_relative_time(text):
                    return text
        return ""

    @staticmethod
    def parse_relative_time(text):
        """Convert a Japanese/English relative time label to a range width."""
        normalized = text.strip().replace(" ", "")
        japanese_units = {
            "秒": 1,
            "分": 60,
            "時間": 60 * 60,
            "日": 24 * 60 * 60,
            "週間": 7 * 24 * 60 * 60,
            "週": 7 * 24 * 60 * 60,
            "か月": 30 * 24 * 60 * 60,
            "ヶ月": 30 * 24 * 60 * 60,
            "月": 30 * 24 * 60 * 60,
            "年": 365 * 24 * 60 * 60,
        }
        match = re.search(
            r"(\d+)(秒|分|時間|日|週間|週|か月|ヶ月|月|年)前", normalized
        )
        if match:
            amount = int(match.group(1))
            return amount, japanese_units[match.group(2)]

        english = re.search(
            r"(\d+)\s*(second|minute|hour|day|week|month|year)s?\s*ago",
            text,
            re.IGNORECASE,
        )
        if english:
            units = {
                "second": 1,
                "minute": 60,
                "hour": 60 * 60,
                "day": 24 * 60 * 60,
                "week": 7 * 24 * 60 * 60,
                "month": 30 * 24 * 60 * 60,
                "year": 365 * 24 * 60 * 60,
            }
            return int(english.group(1)), units[english.group(2).lower()]
        return None

    def record_observation(self, capture_time, relative_text, filename):
        parsed = self.parse_relative_time(relative_text)
        if not parsed:
            self.log(f"相対時間を解析できませんでした: {relative_text or '(取得なし)'}")
            return

        amount, unit_seconds = parsed
        file_exists = os.path.exists(self.observations_file)
        with open(self.observations_file, "a", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter="\t")
            if not file_exists:
                writer.writerow(
                    [
                        "capture_time",
                        "relative_text",
                        "amount",
                        "unit_seconds",
                        "screenshot",
                    ]
                )
            writer.writerow(
                [
                    capture_time.isoformat(timespec="milliseconds"),
                    relative_text,
                    amount,
                    unit_seconds,
                    filename,
                ]
            )
        self.update_estimate_file()

    def load_observations(self):
        if not self.observations_file or not os.path.exists(self.observations_file):
            return []
        observations = []
        with open(self.observations_file, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                try:
                    observations.append(
                        {
                            "capture_time": datetime.fromisoformat(row["capture_time"]),
                            "relative_text": row["relative_text"],
                            "screenshot": row["screenshot"],
                            "amount": int(row["amount"]),
                            "unit_seconds": int(row["unit_seconds"]),
                        }
                    )
                except (KeyError, TypeError, ValueError):
                    continue
        return observations

    def update_estimate_file(self):
        self.estimate_precision = None
        self.estimated_post_time = None
        observations = self.load_observations()
        if not observations:
            return

        lower_bounds = []
        upper_bounds = []
        for item in observations:
            unit = timedelta(seconds=item["unit_seconds"])
            capture_time = item["capture_time"]
            # "N hours ago" means elapsed time is from N to N+1 hours.
            lower_bounds.append(capture_time - unit * (item["amount"] + 1))
            upper_bounds.append(capture_time - unit * item["amount"])

        earliest = max(lower_bounds)
        latest = min(upper_bounds)
        lines = [
            "YouTube投稿時刻 推定結果",
            "=" * 32,
            f"URL: {self.current_url}",
            f"更新日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"観測数: {len(observations)}",
            f"最新表示: {observations[-1]['relative_text']}",
            "",
        ]
        if earliest <= latest:
            estimated = earliest + (latest - earliest) / 2
            precision = (latest - earliest).total_seconds()
            self.estimate_precision = precision
            self.estimated_post_time = estimated
            lines.extend(
                [
                    f"推定投稿時刻: {estimated.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}",
                    f"推定範囲（最早）: {earliest.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}",
                    f"推定範囲（最遅）: {latest.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}",
                    f"推定幅: {precision:.3f} 秒",
                    "",
                    "注: YouTubeの相対時間表示が経過時間を切り捨てて表示する",
                    "前提で計算しています。月・年表示は概算です。",
                ]
            )
            self.log(
                f"投稿時刻推定: {estimated.strftime('%Y-%m-%d %H:%M:%S')} "
                f"(幅 {precision:.3f}秒)"
            )
        else:
            lines.extend(
                [
                    "推定不能: 観測結果の時間範囲が一致しません。",
                    "ページ表示またはPC時刻を確認してください。",
                ]
            )

        with open(self.estimate_file, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(lines) + "\n")

    def prune_images(self, final=False):
        """今回撮影した画像だけを整理。途中は候補4枚と次の候補用の最新3枚を保持。"""
        observations = self.load_observations()
        best = None
        # 切り替わりの直前2枚・直後2枚がそろった組だけを候補にする。
        for index in range(1, len(observations) - 2):
            before_prev, before, after, after_next = observations[index - 1:index + 3]
            if (before["amount"], before["unit_seconds"]) == (after["amount"], after["unit_seconds"]):
                continue
            key = lambda item: (item["amount"], item["unit_seconds"])
            if key(before_prev) != key(before) or key(after_next) != key(after):
                continue
            bounds = []
            for item in (before, after):
                unit = timedelta(seconds=item["unit_seconds"])
                bounds.append((item["capture_time"] - unit * (item["amount"] + 1),
                               item["capture_time"] - unit * item["amount"]))
            width = (min(b[1] for b in bounds) - max(b[0] for b in bounds)).total_seconds()
            names = {item["screenshot"] for item in (before_prev, before, after, after_next)}
            if (0 <= width <= 51 and len(names) == 4
                    and names <= self.session_images
                    and all((Path(self.output_dir) / name).is_file() for name in names)):
                if best is None or width < best[0]:
                    best = (width, names)
        valid = self.estimate_precision is not None and 0 <= self.estimate_precision <= 51
        self.finish_ready = best is not None and valid
        keep = set(best[1]) if best is not None and (not final or valid) else set()
        if not final and observations:
            keep.update(item["screenshot"] for item in observations[-3:])
        root = Path(self.output_dir).resolve()
        for name in list(self.session_images - keep):
            path = (root / name).resolve()
            if path.parent != root or path.suffix.lower() != ".png":
                raise ValueError("実行フォルダー外の画像は削除できません")
            try:
                path.unlink(missing_ok=True)
                self.session_images.discard(name)
            except OSError as error:
                self.log(f"画像削除に失敗: {name}: {error}")
        if final:
            self.log(f"画像整理完了: 保持対象 {len(keep)}枚（推定幅51秒以下かつ切り替わり前2枚・後2枚の計4枚がある場合のみ保存）。")

    def organize_output_directory(self):
        """成功時だけ、推定投稿日時 / URL識別子 の順に実行フォルダーを移す。"""
        if (self.estimate_precision is None or not 0 <= self.estimate_precision <= 51
                or self.estimated_post_time is None):
            return
        root = Path(self.screenshot_dir).resolve()
        source = Path(self.output_dir).resolve()
        key = self.get_output_key(self.current_url)
        destination = root / self.estimated_post_time.strftime("%Y-%m-%d_%H.%M") / key
        destination = destination.resolve()
        if source == destination:
            return
        # 移動対象・移動先がscreenshots配下に収まることを確認する。
        if (source.parent != root / key or not source.name.startswith("main5_")
                or destination.parent.parent != root):
            self.log("保存先整理を中止: 想定外のフォルダーパスです。")
            return
        if destination.exists():
            self.log(f"保存先整理を中止: 同じ日時・URLの保存先が存在します。上書きせず今回の結果は {source} に残します。")
            return
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.rename(destination)
        except OSError as error:
            self.log(f"保存先整理に失敗しました。元の保存先を確認してください: {source}: {error}")
            return
        self.output_dir = str(destination)
        self.observations_file = str(destination / "observations.tsv")
        self.estimate_file = str(destination / "estimated_post_time.txt")
        self.log(f"保存先確定: {destination}")
        # 検証済みの元URLフォルダーだけを対象にし、空の場合に限り削除する。
        # rmdirは中身があると失敗するため、別実行のファイルを削除しない。
        try:
            source.parent.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            pass  # 他の実行結果が残る場合や使用中の場合はそのまま残す。
        else:
            self.log(f"空の元フォルダーを削除しました: {source.parent}")


    def should_continue(self, now, relative_text=""):
        if relative_text:
            self.latest_relative_text = relative_text
        if self.check_deadline is None:
            self.check_deadline = now + timedelta(hours=self.fixed_hours if self.fixed_hours is not None else 1)
        # 指定時間モードでは精度・日単位の表示による早期終了も延長もしない。
        if self.fixed_hours is not None:
            if now >= self.check_deadline:
                self.log(f"終了: 指定した{self.fixed_hours:g}時間が経過しました。")
                return False
            return True
        parsed = self.parse_relative_time(self.latest_relative_text)
        if self.extension_started and parsed and parsed[1] >= 86400:
            self.log(f"終了: 延長中に「{self.latest_relative_text}」を検出しました。")
            return False
        if now < self.check_deadline:
            return True
        if self.estimate_precision is not None and self.estimate_precision <= 51:
            self.log(f"推定成功: 幅 {self.estimate_precision:.3f}秒（51秒以下）。観測を終了します。")
            return False
        self.extension_started = True
        if parsed and parsed[1] >= 86400:
            self.log(f"終了: 推定幅が未達で延長段階に入りましたが、表示が「{self.latest_relative_text}」のため停止します。")
            return False
        width = "推定不能" if self.estimate_precision is None else f"幅 {self.estimate_precision:.3f}秒"
        self.check_deadline = now + timedelta(hours=1)
        self.max_count += 180
        self.log(f"推定未達: {width}。さらに1時間延長します（次回判定: {self.check_deadline:%Y-%m-%d %H:%M:%S}）。")
        return True

    def wait_until(self, target, interval):
        while self.running:
            now = datetime.now()
            if not self.should_continue(now):
                return False
            if now >= target:
                return True
            time.sleep(min(interval, (target - now).total_seconds()))
        return False

    def init_browser(self):
        self.log("ブラウザを起動しています...")
        options = Options()
        options.page_load_strategy = "eager"
        options.add_argument('--headless')  # 画面非表示
        options.add_argument('--remote-debugging-port=0')  # 同時起動時もポートを個別に割り当てる
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--window-size=1920,1080')

        try:
            # Selenium標準の管理機能を使い、webdriver-managerの共有ロックに依存しない。
            driver = webdriver.Chrome(options=options)
            driver.command_executor.client_config.timeout = 15
            driver.set_page_load_timeout(10)
            driver.set_script_timeout(5)
            driver.implicitly_wait(0)
            return driver
        except Exception as e:
            self.log(f"ブラウザ初期化エラー: {e}")
            return None

    def load_for_capture(self, url):
        """全画像の読込完了を待たず、今回読み込んだページの投稿時刻を確認する。"""
        try:
            self.driver.get(url)
        except TimeoutException:
            self.log("ページ読み込みが10秒を超えました。今回は観測せず再試行します。")
            self.driver.execute_script("window.stop();")
            return False
        until = time.monotonic() + 10
        while self.running and self.should_continue(datetime.now()):
            relative_text = self.extract_relative_time()
            if relative_text:
                return self.should_continue(datetime.now(), relative_text)
            if time.monotonic() >= until:
                self.log("投稿時刻が取得できないため、今回は観測せず再試行します。")
                return False
            time.sleep(0.1)
        return False

    def close_browser(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception as error:
                self.log(f"ブラウザ終了時エラー: {error}")
            finally:
                self.driver = None

    def recover_browser(self):
        self.close_browser()
        if not self.running or not self.should_continue(datetime.now()):
            return False
        self.log("ブラウザーとの接続を再作成します。")
        self.driver = self.init_browser()
        return self.driver is not None

    def process_loop(self, url):
        output_key = self.prepare_output_directory(url)
        self.log(f"出力先: screenshots/{output_key}")
        self.driver = self.init_browser()
        if not self.driver:
            self.root.after(0, self.stop_process)
            self.root.after(0, lambda: messagebox.showerror(
                "エラー", "ブラウザの起動に失敗しました。ログを確認してください。"))
            return

        consecutive_errors = 0
        self.check_deadline = datetime.now() + timedelta(hours=self.fixed_hours if self.fixed_hours is not None else 1)

        try:
            while self.running:
                now = datetime.now()
                if not self.should_continue(now):
                    break
                self.target_time, self.reload_time = self.get_next_times(now)

                # リロード待機フェーズ
                if not self.wait_until(self.reload_time, 0.05):
                    break

                # 切断時も例外を外へ漏らさず、期限確認後に再接続する。
                target = self.target_time
                try:
                    self.log("リロード実行")
                    if not self.load_for_capture(url):
                        continue
                except Exception as error:
                    self.log(f"ページ取得エラー: {error}")
                    consecutive_errors += 1
                    if consecutive_errors >= 3 or not self.recover_browser():
                        self.log("復旧できないため処理を終了します。")
                        break
                    continue

                # 撮影待機フェーズ (高頻度監視)
                if not self.wait_until(target, 0.005):
                    break

                # 撮影実行フェーズ (ターゲット時刻ジャスト)
                actual_capture_time = datetime.now()
                # ファイル名はターゲット時刻を基準にする (00秒、05秒、55秒)
                filename_time_str = actual_capture_time.strftime("%Y%m%d%H%M%S_%f")
                filename = f"{filename_time_str}_{output_key}.png"
                filepath = os.path.join(self.output_dir, filename)

                try:
                    relative_text = self.extract_relative_time()
                    if not relative_text or not self.running or not self.should_continue(datetime.now(), relative_text):
                        continue
                    actual_capture_time = datetime.now()
                    self.session_images.add(filename)
                    if not self.driver.save_screenshot(filepath):
                        raise OSError("スクリーンショット保存失敗")
                    diff = (actual_capture_time - target).total_seconds()
                    consecutive_errors = 0
                    if diff > 0.1:
                        self.log(f"予定より{diff:.3f}秒遅れて撮影。実際の観測時刻で推定します。")
                    self.log(
                        f"スクリーンショット取得: {filename} "
                        f"(ズレ: {diff:.3f}秒, 表示: {relative_text or '取得失敗'})"
                    )
                    with self.capture_lock:
                        if not self.running:
                            break
                        self.record_observation(
                            actual_capture_time, relative_text, filename
                        )
                        self.count += 1
                        self.prune_images()
                        if self.finish_ready:
                            self.log("推定幅51秒以内・前後各2枚がそろいました。撮影を終了し、保存先を整理します。")
                            break
                    if not self.should_continue(datetime.now(), relative_text):
                        break
                except Exception as e:
                    self.log(f"スクリーンショット保存エラー: {e}")
                    consecutive_errors += 1
                    if consecutive_errors >= 3 or not self.recover_browser():
                        break

        finally:
            try:
                self.prune_images(final=True)
                self.organize_output_directory()
            finally:
                try:
                    self.close_browser()
                finally:
                    self.driver = None
                    self.log("ブラウザを終了しました。")
                    self.root.after(0, self.stop_process)

if __name__ == "__main__":
    root = tk.Tk()
    app = YouTubeTimeEstimatorApp(root)
    root.mainloop()
