import os
import re
import time
import threading
import csv
from datetime import datetime, timedelta
from urllib.parse import urlparse
import tkinter as tk
from tkinter import messagebox, ttk
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

class YouTubeTimeEstimatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("YouTube Time Estimator (Scheduled Start)")
        self.root.geometry("500x500")
        
        self.running = False
        self.target_time = None
        self.reload_time = None
        self.count = 0
        self.max_count = 180
        self.driver = None
        self.thread = None
        self.output_dir = None
        self.observations_file = None
        self.estimate_file = None
        self.current_url = None
        self.scheduled_start_time = None
        self.last_schedule_refresh_minute = None
        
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

        schedule_frame = tk.LabelFrame(self.root, text="撮影開始日時", padx=10, pady=8)
        schedule_frame.pack(pady=8)
        self.date_var = tk.StringVar()
        self.time_var = tk.StringVar()
        date_options = self.build_date_options()
        self.date_combo = ttk.Combobox(
            schedule_frame,
            textvariable=self.date_var,
            values=date_options,
            state="readonly",
            width=13,
        )
        self.date_combo.grid(row=0, column=0, padx=(0, 8))
        self.date_combo.bind("<<ComboboxSelected>>", self.refresh_time_options)
        self.time_combo = ttk.Combobox(
            schedule_frame,
            textvariable=self.time_var,
            state="readonly",
            width=8,
        )
        self.time_combo.grid(row=0, column=1)
        self.date_var.set(date_options[0])
        self.refresh_time_options()
        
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
            frame, text=f"0 / {self.max_count}", font=("Arial", 12, "bold")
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

        current_minute = now.replace(second=0, microsecond=0)
        if not self.running and current_minute != self.last_schedule_refresh_minute:
            self.last_schedule_refresh_minute = current_minute
            self.refresh_time_options()

        if self.running and self.scheduled_start_time and now < self.scheduled_start_time:
            total_seconds = max(
                0, int((self.scheduled_start_time - now).total_seconds())
            )
            hours, remainder = divmod(total_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            self.lbl_status.config(
                text=f"予約待機中... 開始まで {hours:02d}:{minutes:02d}:{seconds:02d}"
            )
        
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
        self.lbl_count.config(text=f"{self.count} / {self.max_count}")
        
        # Loop every 50ms
        self.root.after(50, self.update_ui_loop)

    def toggle_process(self):
        if self.running:
            self.stop_process()
        else:
            self.start_process()

    @staticmethod
    def build_date_options(now=None, days=366):
        now = now or datetime.now()
        return [
            (now.date() + timedelta(days=offset)).isoformat()
            for offset in range(days)
        ]

    @staticmethod
    def build_future_time_options(selected_date, now=None):
        now = now or datetime.now()
        try:
            date_value = datetime.strptime(selected_date, "%Y-%m-%d").date()
        except ValueError:
            return []

        midnight = datetime.combine(date_value, datetime.min.time())
        options = []
        for hour in range(24):
            for minute in range(60):
                candidate = midnight.replace(hour=hour, minute=minute)
                if candidate > now:
                    options.append(candidate.strftime("%H:%M"))
        return options

    def refresh_time_options(self, _event=None):
        previous = self.time_var.get()
        options = self.build_future_time_options(self.date_var.get())
        self.time_combo["values"] = options
        if previous in options:
            self.time_var.set(previous)
        elif options:
            self.time_var.set(options[0])
        else:
            self.time_var.set("")

    def get_selected_start_time(self):
        if not self.date_var.get() or not self.time_var.get():
            return None
        try:
            return datetime.strptime(
                f"{self.date_var.get()} {self.time_var.get()}",
                "%Y-%m-%d %H:%M",
            )
        except ValueError:
            return None

    def start_process(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showerror("エラー", "URLを入力してください。")
            return

        scheduled_start = self.get_selected_start_time()
        if not scheduled_start or scheduled_start <= datetime.now():
            self.refresh_time_options()
            messagebox.showerror(
                "エラー",
                "過去の日時は選択できません。未来の開始日時を選んでください。",
            )
            return
            
        self.running = True
        self.count = 0
        self.scheduled_start_time = scheduled_start
        self.btn_start.config(text="停止", bg="#F44336")
        self.date_combo.config(state="disabled")
        self.time_combo.config(state="disabled")
        self.lbl_status.config(text="予約待機中...")
        self.log(
            f"予約受付: URL={url}, "
            f"開始={scheduled_start.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        
        self.thread = threading.Thread(
            target=self.wait_for_scheduled_start,
            args=(url, scheduled_start),
            daemon=True,
        )
        self.thread.start()

    def wait_for_scheduled_start(self, url, scheduled_start):
        browser_warmup_time = scheduled_start - timedelta(seconds=20)
        while self.running and datetime.now() < browser_warmup_time:
            remaining = (browser_warmup_time - datetime.now()).total_seconds()
            time.sleep(min(0.5, max(0.05, remaining)))
        if self.running:
            self.process_loop(url, not_before=scheduled_start)

    def stop_process(self):
        self.running = False
        self.btn_start.config(text="開始", bg="#4CAF50")
        self.lbl_status.config(text="待機中...")
        self.target_time = None
        self.reload_time = None
        self.scheduled_start_time = None
        self.date_combo.config(state="readonly")
        self.time_combo.config(state="readonly")
        self.refresh_time_options()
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
            
        # リロード時刻はターゲットの3秒前
        reload_time = target - timedelta(seconds=3)
        return target, reload_time

    def get_output_key(self, url):
        """Return a stable, filesystem-safe key for the supplied URL."""
        path_parts = [part for part in urlparse(url).path.split("/") if part]
        resource_id = path_parts[-1] if path_parts else url
        suffix = resource_id[-10:] if len(resource_id) >= 10 else resource_id
        return re.sub(r'[\\/:*?"<>|]', "_", suffix) or "unknown"

    def prepare_output_directory(self, url):
        output_key = self.get_output_key(url)
        self.output_dir = os.path.join(self.screenshot_dir, output_key)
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
                            "amount": int(row["amount"]),
                            "unit_seconds": int(row["unit_seconds"]),
                        }
                    )
                except (KeyError, TypeError, ValueError):
                    continue
        return observations

    def update_estimate_file(self):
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

    def init_browser(self):
        self.log("ブラウザを起動しています...")
        options = Options()
        options.add_argument('--headless')  # 画面非表示
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--window-size=1920,1080')
        
        try:
            service = Service(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=options)
            driver.implicitly_wait(10)
            return driver
        except Exception as e:
            self.log(f"ブラウザ初期化エラー: {e}")
            return None

    def process_loop(self, url, not_before=None):
        output_key = self.prepare_output_directory(url)
        self.log(f"出力先: screenshots/{output_key}")
        self.driver = self.init_browser()
        if not self.driver:
            self.root.after(0, self.stop_process)
            messagebox.showerror("エラー", "ブラウザの起動に失敗しました。ログを確認してください。")
            return

        while self.running and not_before and datetime.now() < not_before:
            remaining = (not_before - datetime.now()).total_seconds()
            time.sleep(min(0.05, max(0.005, remaining)))

        if not self.running:
            if self.driver:
                self.driver.quit()
                self.driver = None
            return

        self.root.after(0, lambda: self.lbl_status.config(text="実行中..."))
        self.log("予約時刻に到達しました。180点の撮影を開始します。")
            
        is_first_access = True
        
        try:
            while self.running and self.count < self.max_count:
                now = datetime.now()
                self.target_time, self.reload_time = self.get_next_times(now)
                
                # リロード待機フェーズ
                while datetime.now() < self.reload_time:
                    if not self.running:
                        break
                    time.sleep(0.05)
                
                if not self.running:
                    break
                    
                # リロード実行フェーズ
                try:
                    if is_first_access:
                        self.log("初回アクセス中...")
                        self.driver.get(url)
                        is_first_access = False
                    else:
                        self.log("リロード実行")
                        self.driver.get(url) # リフレッシュよりも確実な再読み込みのためgetを使用
                except Exception as e:
                    self.log(f"ページ読み込みエラー: {e}")
                    # エラーでもリトライできるように進める
                
                # リロード完了後、現在の時刻をチェックし、ターゲット時刻を過ぎていないか確認
                now_after_reload = datetime.now()
                if now_after_reload >= self.target_time:
                    self.log("missed timing: リロードに時間がかかりすぎました。")
                    continue
                    
                # 撮影待機フェーズ (高頻度監視)
                while datetime.now() < self.target_time:
                    if not self.running:
                        break
                    time.sleep(0.005) # 5ms待機
                    
                if not self.running:
                    break
                    
                # 撮影実行フェーズ (ターゲット時刻ジャスト)
                actual_capture_time = datetime.now()
                # ファイル名はターゲット時刻を基準にする (00秒、05秒、55秒)
                filename_time_str = self.target_time.strftime("%Y%m%d%H%M%S")
                filename = f"{filename_time_str}_{output_key}.png"
                filepath = os.path.join(self.output_dir, filename)
                
                try:
                    self.driver.save_screenshot(filepath)
                    relative_text = self.extract_relative_time()
                    diff = (actual_capture_time - self.target_time).total_seconds()
                    self.log(
                        f"スクリーンショット取得: {filename} "
                        f"(ズレ: {diff:.3f}秒, 表示: {relative_text or '取得失敗'})"
                    )
                    self.record_observation(
                        actual_capture_time, relative_text, filename
                    )
                    self.count += 1
                except Exception as e:
                    self.log(f"スクリーンショット保存エラー: {e}")
                    
        finally:
            if self.driver:
                self.driver.quit()
                self.driver = None
            self.log("ブラウザを終了しました。")
            if self.count >= self.max_count:
                self.log(f"規定回数({self.max_count}回)の実行が完了しました。")
            self.root.after(0, self.stop_process)

if __name__ == "__main__":
    root = tk.Tk()
    app = YouTubeTimeEstimatorApp(root)
    root.mainloop()
