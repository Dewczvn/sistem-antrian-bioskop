SISTEM PEMESANAN TIKET BIOSKOP BOYOLALI

CARA MENJALANKAN DI WINDOWS / PYCHARM
1. Ekstrak file ZIP ini ke folder komputer Anda.
2. Buka folder "bioskop" di PyCharm (File > Open > pilih folder bioskop).
3. Buka Terminal PyCharm dan jalankan:
   python -m venv .venv
   .venv\Scripts\activate
   python -m pip install -r requirements.txt
   python app.py
4. Buka browser dan akses: http://127.0.0.1:5000

AKUN DEMO ADMIN
Email    : admin@bioskop.local
Password : admin123

KODE PROMO AKTIF
- HEMAT10  : Diskon 10% (maks. Rp25.000)
- PELAJAR  : Diskon 15% (maks. Rp30.000)
- RAME     : Diskon 12% untuk pembelian minimal 4 kursi

MENJALANKAN PENGUJIAN UNIT
python -m unittest discover -s test -v
