-- db/demo_data.sql — data demo FIKTIF (13 pengajuan kredit + 12 klaim asuransi) seperti di PC kelas.
-- Opsional: menggantikan seed minimal dari seed.sql supaya angka di demo/deck cocok (mis. pending = 5).
-- Jalankan: docker compose exec -T postgres psql -U teddy_admin -d teddy_operasional < db/demo_data.sql
BEGIN;
TRUNCATE pengajuan_kredit, klaim_asuransi RESTART IDENTITY;

INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00231', 'Budi Santoso', 50000000.00, 'pending', '2026-09-22', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00305', 'Andi Wijaya', 100000000.00, 'ditolak', '2026-09-19', 'Skor kredit di bawah ambang batas minimum');
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00412', 'Siti Rahma', 75000000.00, 'disetujui', '2026-09-14', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00418', 'Dewi Lestari', 30000000.00, 'pending', '2026-09-23', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00420', 'Rudi Hartono', 250000000.00, 'pending', '2026-09-24', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00377', 'Joko Prasetyo', 120000000.00, 'pencairan', '2026-09-09', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00388', 'Maya Sari', 200000000.00, 'ditolak', '2026-09-17', 'Rasio cicilan terhadap penghasilan melebihi batas');
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00425', 'Agus Setiawan', 45000000.00, 'disetujui', '2026-09-11', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00431', 'Rina Kartika', 15000000.00, 'pencairan', '2026-09-02', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00437', 'Hendra Gunawan', 500000000.00, 'pending', '2026-09-20', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00442', 'Fitri Handayani', 80000000.00, 'ditolak', '2026-09-15', 'Dokumen penghasilan tidak lengkap');
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00446', 'Bambang Susilo', 60000000.00, 'disetujui', '2026-09-08', NULL);
INSERT INTO pengajuan_kredit (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) VALUES ('N-00451', 'Lina Marlina', 35000000.00, 'pending', '2026-09-22', NULL);

INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00305', 'Andi Wijaya', 'kendaraan', 15000000.00, 'disetujui', '2026-09-04');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00231', 'Budi Santoso', 'kesehatan', 8500000.00, 'diproses', '2026-09-21');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00412', 'Siti Rahma', 'kendaraan', 12000000.00, 'pending', '2026-09-23');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00388', 'Maya Sari', 'kesehatan', 25000000.00, 'ditolak', '2026-09-12');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00377', 'Joko Prasetyo', 'kendaraan', 18500000.00, 'diproses', '2026-09-16');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00425', 'Agus Setiawan', 'kesehatan', 6750000.00, 'disetujui', '2026-09-05');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00442', 'Fitri Handayani', 'jiwa', 100000000.00, 'diproses', '2026-09-19');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00455', 'Wahyu Nugroho', 'properti', 45000000.00, 'pending', '2026-09-24');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00305', 'Andi Wijaya', 'kesehatan', 4200000.00, 'disetujui', '2026-09-10');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00460', 'Yuni Astuti', 'kecelakaan', 9000000.00, 'ditolak', '2026-09-01');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00431', 'Rina Kartika', 'kesehatan', 3500000.00, 'disetujui', '2026-09-14');
INSERT INTO klaim_asuransi (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) VALUES ('N-00464', 'Eko Saputra', 'kendaraan', 22000000.00, 'diproses', '2026-09-18');

COMMIT;
