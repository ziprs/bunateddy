# Test set berlabel Module 21. Modul memakai sop-pengajuan-kredit.md (NALA) yang
# tidak ada di TEDDY; di sini jenis pertanyaannya sama, diambil dari
# knowledge-base/pengajuan-kredit-bank-jatim.md. Setiap kata di must_contain
# disalin persis dari dokumen itu (bukan parafrase).
QA_TESTSET = [
    {
        "question": "Apa saja syarat pengajuan kredit untuk nasabah perorangan?",
        "must_contain": ["KTP", "Kartu Keluarga", "Slip gaji", "jaminan"],
    },
    {
        "question": "Dokumen apa yang dibutuhkan badan usaha untuk mengajukan Kredit Modal Kerja?",
        "must_contain": ["NPWP pengurus perseroan", "Laporan keuangan 2 tahun terakhir", "rekening koran"],
    },
    {
        "question": "Berapa usia minimal dan maksimal pemohon Kredit Kendaraan Bermotor?",
        "must_contain": ["minimal 21 tahun", "maksimal 65 tahun"],
    },
    {
        "question": "Apa saja yang dinilai bank setelah formulir permohonan kredit diajukan?",
        "must_contain": ["pengecekan SLIK", "survei usaha", "analisa kelayakan kredit"],
    },
    {
        "question": "Berapa suku bunga Kredit Kendaraan Bermotor untuk mobil dan motor?",
        "must_contain": ["9,25", "per tahun untuk motor"],
    },
    {
        "question": "Berapa limit Kredit Multiguna?",
        "must_contain": ["Rp10 juta", "Rp500 juta", "90% dari gaji"],
    },
    {
        "question": "Berapa denda keterlambatan angsuran KKB?",
        "must_contain": ["0,16% per hari", "angsuran tertunggak"],
    },
    {
        "question": "Kapan NPWP dibutuhkan untuk pengajuan KUR?",
        "must_contain": ["di atas Rp50 juta"],
    },
    {
        "question": "Bagaimana cara menghubungi Call Center Bank Jatim?",
        "must_contain": ["14044", "info@bankjatim.co.id"],
    },
    {
        "question": "Apa saja jenis kredit yang dilayani Bank Jatim?",
        "must_contain": ["Kredit Multiguna", "Kredit Kendaraan Bermotor", "Kredit Usaha Rakyat", "Kredit Modal Kerja"],
    },
]
