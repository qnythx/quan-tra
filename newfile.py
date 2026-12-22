import glob, os, shutil, site, subprocess, sys, urllib.request

# 1. Xóa sạch bản pip bị lỗi trong site-packages
for sp in site.getsitepackages():
    for path in glob.glob(os.path.join(sp, "pip*")):
        print("Xóa:", path)
        shutil.rmtree(path, ignore_errors=True)

# 2. Tải và cài lại pip sạch sẽ
urllib.request.urlretrieve("https://bootstrap.pypa.io/get-pip.py", "get-pip.py")
subprocess.run([sys.executable, "get-pip.py", "--force-reinstall"], check=True)

# 3. Cài thư viện bot
pkgs = [
    "discord.py>=2.3",
    "aiohttp",
    "yt-dlp",
    "yt-dlp-ejs",
    "google-genai",
    "pytz",
    "deep-translator",
    "Pillow",
    "PyNaCl",
    "davey>=0.0.3,<0.2",
    "deno",
]
for p in pkgs:
    print(f"=== Đang cài: {p} ===")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", p])
    if r.returncode != 0:
        print(f"[Bỏ qua vì không tương thích Pydroid]: {p}")

print("HOÀN TẤT! Giờ mở main.py chạy bot được rồi.")
