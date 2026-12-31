"""Every sentence the app shows, in Indonesian and English."""

LANGUAGES = ("id", "en")          # the order of each pair below

TEXT = {
    # Progress
    "resolving": ("Memeriksa tautan", "Checking the link"),
    "fetching": ("Mengambil postingan", "Getting the post"),
    "extracting": ("Membaca ucapan, teks, dan gambar", "Reading speech, text and images"),
    "answering": ("Menulis jawaban dengan {model}", "Writing the answer with {model}"),
    "saving": ("Menyimpan ke riwayat", "Saving to your history"),
    "opening": ("Membuka dari riwayat", "Opening from your history"),
    "ready": ("Selesai", "Done"),
    # Report
    "title": ("Laporan postingan", "Post report"),
    "question": ("Pertanyaan", "Question"),
    "answer": ("Jawaban", "Answer"),
    "summary": ("Ringkasan", "Summary"),
    "observations": ("Poin utama", "Key points"),
    "interpretations": ("Insight (interpretasi)", "Insights (interpretation)"),
    "recommendations": ("Langkah berikutnya", "What to do next"),
    "conflicts": ("Bagian yang bertentangan", "Conflicts"),
    "unanswered": ("Belum terjawab", "Unanswered questions"),
    "coverage": ("Cakupan", "Coverage"),
    "evidence": ("Bukti", "Evidence"),
    "partial_answer": ("Terjawab sebagian", "Partly answered"),
    "unanswerable": ("Tidak dapat dijawab dari postingan ini", "This post does not answer it"),
    "answer_failed": (
        "Jawaban yang dapat diverifikasi tidak berhasil dibuat. Coba lagi atau ubah pertanyaannya.",
        "No verified answer could be produced. Try again or reword the question.",
    ),
    "removed": (
        "{n} klaim dihapus karena rujukannya tidak valid.",
        "{n} claim(s) removed because their references were not valid.",
    ),
    "limits": (
        "Laporan ini menjelaskan isi postingan. Kebenaran isinya di dunia nyata tidak diperiksa.",
        "This report describes the post. It does not check whether the post is true.",
    ),
    "source": ("Sumber", "Source"),
    "uploaded": ("Materi yang Anda unggah", "Material you supplied"),
    "author": ("Kreator", "Creator"),
    "captured": ("Diambil", "Captured"),
    "model": ("Model", "Model"),
    "unclear": ("kurang jelas", "unclear"),
    # Evidence kinds and coverage rows
    "caption": ("Caption", "Caption"),
    "speech": ("Ucapan", "Speech"),
    "ocr": ("Teks di layar", "On-screen text"),
    "frame": ("Gambar video", "Video frame"),
    "visuals": ("Gambar video", "Video frames"),
    "screen_text": ("Teks di layar", "On-screen text"),
    # Coverage statuses
    "available": ("tersedia", "available"),
    "sampled": ("diambil sebagian secara berkala", "checked at intervals"),
    "partial": ("sebagian hilang", "partly missing"),
    "absent": ("tidak ditemukan", "none found"),
    "unavailable": ("tidak dapat diakses", "not accessible"),
    "failed": ("gagal diproses", "could not be processed"),
    # Methods
    "platform": ("dari platform", "from the platform"),
    "supplied_by_user": ("teks dari Anda", "text you supplied"),
    "platform_captions": ("takarir platform", "platform captions"),
    "local_transcription": ("ditranskripsi di komputer ini", "transcribed on this computer"),
    "local_ocr": ("dibaca di komputer ini", "read on this computer"),
    "no_audio_track": ("video tanpa audio", "the video has no audio track"),
    "sampled_frame": ("{n} gambar", "{n} frame(s)"),
    "other_media": ("Foto atau video lain", "Other photos or videos"),
    "first_video_only": ("{n} lainnya di postingan ini tidak dibaca", "{n} more in this post not read"),
    "gap": ("jarak terbesar {s} detik", "largest gap {s} seconds"),
    "missing": ("hilang pada {times}", "missing at {times}"),
    "images_sent": ("{n} gambar berbeda dikirim ke model", "{n} distinct frames sent to the model"),
    "images_skipped": ("{n} gambar berbeda lain tidak dikirim", "{n} other distinct frames not sent"),
    # Problems
    "not_a_link": ("Ini bukan tautan yang valid.", "This is not a valid link."),
    "unsupported_host": (
        "Tautan ini belum didukung. Gunakan TikTok, YouTube, Instagram, X, Facebook, atau LinkedIn, atau unggah videonya.",
        "This link is not supported yet. Use TikTok, YouTube, Instagram, X, Facebook or LinkedIn, or upload the video.",
    ),
    "photo_post": (
        "Postingan foto TikTok belum didukung. Gunakan tautan video.",
        "TikTok photo posts are not supported yet. Use a video link.",
    ),
    "not_a_post": (
        "Tautan ini tidak mengarah ke satu postingan. Buka postingannya, pilih Bagikan, lalu salin tautannya. Profil, playlist, dan beranda tidak didukung.",
        "This link does not lead to a single post. Open the post, choose Share, and copy its link. Profiles, playlists and feeds are not supported.",
    ),
    "too_many_redirects": ("Tautan ini dialihkan terlalu banyak kali.", "This link redirects too many times."),
    "post_blocked": (
        "Postingan ini tidak dapat dibaca. Mungkin privat, sudah dihapus, atau akun Anda tidak dapat melihatnya. Jika login sudah lama, putuskan lalu masuk lagi di Akun. Unggah video yang boleh Anda gunakan, atau tempel teksnya.",
        "This post could not be read. It may be private, deleted, or not visible to your account. If you signed in long ago, disconnect and sign in again under Accounts. Upload a video you may use, or paste its text.",
    ),
    "download_failed": (
        "Postingan ini terbaca, tetapi videonya gagal diunduh. Ini bukan masalah login. Coba lagi, atau unggah videonya.",
        "This post was found, but its video could not be downloaded. This is not a login problem. Try again, or upload the video.",
    ),
    "login_required": (
        "Postingan ini tidak dapat dibaca tanpa login. Mungkin platform mewajibkan login, atau postingannya privat atau sudah dihapus. Coba Analisis sekali lagi dulu, karena penolakan kadang hanya sementara.",
        "This post cannot be read without signing in. The platform may require a login, or the post may be private or deleted. Try Analyze once more first, because refusals are sometimes temporary.",
    ),
    "login_not_found": (
        "Login tidak ditemukan di {detail}. Masuk ke platform ini di {detail}, lalu coba lagi. Jika macOS meminta izin, pilih Izinkan.",
        "No login was found in {detail}. Sign in to this platform in {detail}, then try again. If macOS asks for permission, choose Allow.",
    ),
    "window_unavailable": (
        "Jendela login membutuhkan Firefox. Pasang Firefox, lalu coba lagi.",
        "The login window needs Firefox. Install Firefox, then try again.",
    ),
    "window_not_signed_in": (
        "Login belum selesai. Klik Masuk untuk mencoba lagi.",
        "Sign-in was not completed. Select Sign in to try again.",
    ),
    "platform_unreadable": (
        "Ini postingan Threads. Threads tidak membagikan isi postingan ke aplikasi lain. Tempel teksnya atau unggah videonya.",
        "This is a Threads post. Threads does not share post content with other apps. Paste its text or upload its video.",
    ),
    "live_video": (
        "Siaran langsung belum dapat dianalisis. Coba lagi setelah siarannya selesai.",
        "Live videos cannot be analyzed yet. Try again after the broadcast ends.",
    ),
    "no_evidence": (
        "Tidak ada ucapan, teks, atau gambar yang dapat dibaca. Unggah video lain atau tempel teksnya.",
        "No speech, text or images could be read. Upload another video or paste the text.",
    ),
    "nothing_supplied": ("Unggah video atau tempel teks terlebih dahulu.", "Upload a video or paste some text first."),
    "bad_video": (
        "File video tidak ditemukan atau formatnya tidak didukung (MP4, MOV, WebM, MKV, M4V).",
        "The video file was not found or its format is not supported (MP4, MOV, WebM, MKV, M4V).",
    ),
    "too_long": ("Video lebih dari 60 menit belum didukung.", "Videos over 60 minutes are not supported yet."),
    "unreachable": (
        "Platform ini tidak merespons. Periksa koneksi lalu coba lagi.",
        "The platform did not respond. Check your connection and try again.",
    ),
    "use_saved": ("Gunakan salinan dari {time}", "Use the copy from {time}"),
    "record_expired": (
        "Materi ini sudah dihapus dari komputer ini. Buka lagi dari Riwayat, atau analisis postingannya lagi.",
        "This material has been deleted from this computer. Open it from History, or analyze the post again.",
    ),
    "model_sign_in": (
        "Claude Code belum masuk. Buka terminal, jalankan `claude`, ketik /login, lalu coba lagi. Bukti tetap tersimpan.",
        "Claude Code is not signed in. Open a terminal, run `claude`, type /login, then try again. The evidence is kept.",
    ),
    "model_missing": (
        "Claude Code tidak ditemukan di komputer ini. Pasang dari https://claude.com/claude-code, lalu coba lagi.",
        "Claude Code was not found on this computer. Install it from https://claude.com/claude-code, then try again.",
    ),
    "model_unknown": (
        "Model ini tidak tersedia untuk akun Anda.",
        "This model is not available for your account.",
    ),
    "model_limit": (
        "Batas penggunaan Claude tercapai. Coba lagi nanti; bukti tetap tersimpan.",
        "Claude's usage limit was reached. Try again later; the evidence is kept.",
    ),
    "model_unsafe": (
        "Dihentikan: Claude Code berjalan dengan alat yang seharusnya mati. Perbarui Claude Code, lalu coba lagi.",
        "Stopped: Claude Code started with tools that should be off. Update Claude Code, then try again.",
    ),
    "model_failed": (
        "Claude sedang bermasalah ({detail}). Coba lagi; bukti tetap tersimpan.",
        "Claude had a problem ({detail}). Try again; the evidence is kept.",
    ),
    "model_billed": (
        "Dihentikan: Claude Code memakai kunci API berbayar, bukan paket Claude Anda. Jalankan `claude`, ketik /login, lalu pilih akun Claude.",
        "Stopped: Claude Code is using a billed API key instead of your Claude plan. Run `claude`, type /login, and choose your Claude account.",
    ),
    "model_refused": (
        "Claude tidak bersedia menganalisis postingan ini. Bukti tetap dapat dilihat.",
        "Claude declined to analyze this post. You can still view the evidence.",
    ),
    "model_bad_format": (
        "Claude tidak menghasilkan laporan yang lengkap. Coba lagi; bukti tetap tersimpan.",
        "Claude did not return a complete report. Try again; the evidence is kept.",
    ),
    "unexpected": ("Terjadi kesalahan tak terduga.", "Something unexpected went wrong."),
    "login_unreachable": (
        "Halaman login tidak dapat dimuat. Periksa koneksi internet, lalu muat ulang halaman ini.",
        "The sign-in form could not be loaded. Check your internet connection, then reload this page.",
    ),
    "login_refused": (
        "Login tidak dapat diverifikasi. Periksa jam komputer ini dan pengaturan Clerk, lalu muat ulang halaman ini.",
        "Your sign-in could not be verified. Check this computer's clock and the Clerk settings, then reload this page.",
    ),
    "history_not_saved": (
        "Jawaban ini belum tersimpan di riwayat. Coba simpan lagi sebelum menutup halaman ini.",
        "This answer is not in your history yet. Try saving again before you close this page.",
    ),
    "history_unavailable": (
        "Riwayat tidak dapat dibuka. Periksa koneksi lalu coba lagi.",
        "Your history could not be opened. Check your connection and try again.",
    ),
    "history_not_deleted": (
        "Belum semuanya terhapus dari riwayat. Coba hapus lagi.",
        "Not everything was deleted from your history. Try deleting again.",
    ),
    # Interface
    "sign_in_lead": (
        "Masuk atau buat akun untuk mulai. Analisis Anda tersimpan di riwayat akun Anda.",
        "Sign in or create an account to start. Your analyses are kept in your account's history.",
    ),
    "loading": ("Memuat…", "Loading…"),
    "history": ("Riwayat", "History"),
    "history_lead": ("Semua postingan yang pernah Anda analisis, terbaru di atas.", "Every post you have analyzed, newest first."),
    "history_empty": ("Belum ada riwayat. Analisis pertama Anda akan muncul di sini.", "Nothing here yet. Your first analysis will appear here."),
    "history_notice": (
        "Video, bukti, dan jawabannya disimpan di riwayat Anda di Cloudflare sampai Anda menghapusnya.",
        "The video, evidence and answers are kept in your history on Cloudflare until you delete them.",
    ),
    "history_answers": ("{n} jawaban", "{n} answer(s)"),
    "history_more": ("Tampilkan lebih banyak", "Show more"),
    "history_mine": ("Milik saya", "Mine"),
    "history_shared": ("Dibagikan ke saya", "Shared with me"),
    "shared_lead": ("Analisis yang dibagikan teman kepada Anda, terbaru di atas.", "Analyses your friends share with you, newest first."),
    "shared_upload": ("Materi unggahan", "Uploaded material"),
    "shared_empty": ("Belum ada yang dibagikan teman kepada Anda.", "Friends have not shared anything with you yet."),
    "shared_by": ("Dari {name}", "From {name}"),
    "shared_to": ("Dibagikan ke {n} teman", "Shared with {n} friend(s)"),
    "shared_open": (
        "Dibagikan oleh {name}. Jika Anda bertanya hal lain, salinannya disimpan di riwayat Anda.",
        "Shared by {name}. If you ask something else, a copy is kept in your own history.",
    ),
    "label": ("Label", "Label"),
    "label_all": ("Semua", "All"),
    "label_title": ("Beri label", "Add labels"),
    "label_filter": ("Saring menurut label", "Filter by label"),
    "label_choose": ("Label Anda", "Your labels"),
    "label_new": ("Label baru", "New label"),
    "label_example": ("Misalnya: Resep", "For example: Recipes"),
    "label_add": ("Tambah", "Add"),
    "label_notice": ("Hanya Anda yang melihat label.", "Only you can see labels."),
    "label_invalid": ("Isi label, maksimal 30 karakter.", "Enter a label of up to 30 characters."),
    "labels_unavailable": (
        "Label tidak dapat dibuka atau diubah. Periksa koneksi lalu coba lagi.",
        "Your labels could not be opened or changed. Check your connection and try again.",
    ),
    "share": ("Bagikan", "Share"),
    "share_title": ("Bagikan ke teman", "Share with friends"),
    "share_notice": (
        "Teman dapat melihat video, bukti, serta semua pertanyaan dan jawaban, termasuk yang Anda tambahkan nanti.",
        "Friends can see the video, the evidence and all questions and answers, including ones you add later.",
    ),
    "share_stop": ("Berhenti", "Stop"),
    "share_no_friends": ("Tambahkan teman terlebih dahulu.", "Add a friend first."),
    "share_ended": ("Materi ini tidak lagi dibagikan kepada Anda.", "This is no longer shared with you."),
    "close": ("Tutup", "Close"),
    "friends": ("Teman", "Friends"),
    "friends_lead": (
        "Bertukar kode teman, lalu bagikan analisis dari riwayat Anda.",
        "Exchange friend codes, then share analyses from your history.",
    ),
    "friends_empty": ("Belum ada teman.", "No friends yet."),
    "friend_name": ("Nama yang dilihat teman", "Name your friends see"),
    "friend_name_hint": ("Isi nama untuk mendapatkan kode teman Anda.", "Enter a name to get your friend code."),
    "friend_save": ("Simpan", "Save"),
    "friend_code": ("Kode teman Anda", "Your friend code"),
    "friend_copy": ("Salin", "Copy"),
    "friend_copied": ("Tersalin", "Copied"),
    "friend_add_label": ("Tambah teman dengan kodenya", "Add a friend by their code"),
    "friend_add": ("Tambah", "Add"),
    "friend_requests": ("Permintaan pertemanan", "Friend requests"),
    "friend_sent": ("Menunggu diterima", "Waiting to be accepted"),
    "friend_accept": ("Terima", "Accept"),
    "friend_decline": ("Tolak", "Decline"),
    "friend_remove": ("Hapus", "Remove"),
    "friend_remove_confirm": (
        "Hapus {name} dari teman? Semua yang saling dibagikan tidak dapat dibuka lagi.",
        "Remove {name} from your friends? Neither of you can open what the other shared.",
    ),
    "friend_name_invalid": ("Isi nama, maksimal 40 karakter.", "Enter a name of up to 40 characters."),
    "friend_not_found": ("Tidak ada teman dengan kode ini. Periksa kodenya.", "No one was found with this code. Check the code."),
    "friend_self": ("Ini kode Anda sendiri. Masukkan kode teman Anda.", "This is your own code. Enter your friend's code."),
    "friends_unavailable": (
        "Daftar teman tidak dapat dibuka atau diubah. Periksa koneksi lalu coba lagi.",
        "Your friends could not be opened or changed. Check your connection and try again.",
    ),
    "delete_entry": ("Hapus", "Delete"),
    "save_again": ("Simpan lagi", "Save again"),
    "headline": ("Apa sebenarnya isi postingan ini?", "What is this post really saying?"),
    "tagline": (
        "Tempel satu tautan dari media sosial. Setiap poin dalam jawabannya mengarah ke bukti aslinya.",
        "Paste one social media link. Every point in the answer leads back to the original evidence.",
    ),
    "from_link": ("Tautan", "Link"),
    "from_video": ("Video", "Video"),
    "from_text": ("Teks", "Text"),
    "input_type": ("Jenis materi", "Type of material"),
    "link": ("Tautan postingan", "Post link"),
    "link_hint": ("Platform dikenali otomatis: {platforms}.", "The platform is detected automatically: {platforms}."),
    "detected": ("Terdeteksi: {platform}", "Detected: {platform}"),
    "fetching_from": ("Mengambil postingan dari {platform}", "Getting the post from {platform}"),
    "login_active": ("Terdeteksi: {platform}. Akun terhubung.", "Detected: {platform}. Account connected."),
    "login_open": ("Masuk ke {platform}", "Sign in to {platform}"),
    "login_other": ("Tanpa login:", "Without signing in:"),
    "accounts": ("Akun", "Accounts"),
    "accounts_title": ("Akun media sosial", "Social media accounts"),
    "accounts_lead": (
        "Masuk sekali untuk membuka postingan yang mewajibkan login. Postingan publik tidak memerlukannya.",
        "Sign in once to open posts that require a login. Public posts do not need one.",
    ),
    "accounts_google": ("Masuk dengan akun Google Anda", "Sign in with your Google account"),
    "accounts_threads": ("Login tidak membantu. Tempel teks atau unggah videonya.", "A login does not help. Paste the text or upload the video."),
    "connected": ("Terhubung", "Connected"),
    "connected_from": ("Terhubung dari {browser}, sampai aplikasi berhenti", "Connected from {browser}, until the app stops"),
    "not_connected": ("Belum terhubung", "Not connected"),
    "sign_in": ("Masuk", "Sign in"),
    "window_open": (
        "Masuk di jendela Firefox yang terbuka. Jendela itu akan menutup sendiri setelah selesai.",
        "Sign in in the Firefox window that opened. It closes by itself when you are done.",
    ),
    "window_done": ("Saya sudah masuk", "I have signed in"),
    "disconnect": ("Putuskan", "Disconnect"),
    "disconnect_all": ("Hapus semua login", "Delete all logins"),
    "back": ("Kembali", "Back"),
    "accounts_other": ("Cara lain: pakai login dari browser Anda", "Another way: use a login from your browser"),
    "accounts_browser": ("Browser tempat Anda sudah masuk", "Browser where you are already signed in"),
    "accounts_all": ("Hubungkan semua", "Connect all"),
    "accounts_waiting": ("Membaca login… Jika macOS meminta izin, pilih Izinkan.", "Reading logins… If macOS asks for permission, choose Allow."),
    "login_privacy": (
        "Anda masuk di halaman resmi platform, jadi aplikasi ini tidak pernah melihat kata sandi Anda. Login disimpan di komputer ini, dalam profil Firefox terpisah, sampai Anda menghapusnya, dan tidak dikirim ke Claude. Login hanya dipakai jika postingan tidak dapat dibuka tanpanya. Platform dapat membatasi akun yang dipakai aplikasi otomatis.",
        "You sign in on the platform's own page, so this app never sees your password. Logins are kept on this computer, in a separate Firefox profile, until you delete them, and are not sent to Claude. A login is used only when a post cannot be opened without it. Platforms may limit accounts used by automated apps.",
    ),
    "paste_instead": ("Tempel teks", "Paste the text"),
    "drop_video": ("Seret video ke sini atau pilih file", "Drop a video here or choose a file"),
    "video_limits": ("MP4, MOV, WebM, MKV atau M4V, maksimal 500 MB dan 60 menit", "MP4, MOV, WebM, MKV or M4V, up to 500 MB and 60 minutes"),
    "remove_video": ("Hapus video", "Remove video"),
    "video_too_large": ("Video ini lebih dari 500 MB.", "This video is larger than 500 MB."),
    "caption_optional": ("Caption (opsional)", "Caption (optional)"),
    "post_text": ("Teks postingan", "Post text"),
    "question_optional": ("Pertanyaan (opsional)", "Question (optional)"),
    "question_example": ("Misalnya: Apakah harganya sudah termasuk parkir?", "For example: Does the price include parking?"),
    "question_hint": ("Kosongkan untuk mendapat ringkasan dan insight.", "Leave empty to get a summary and insights."),
    "summarize": ("Ringkas postingan ini", "Summarize this post"),
    "analyze": ("Analisis", "Analyze"),
    "uploading": ("Mengunggah video", "Uploading the video"),
    "disclosure": (
        "Caption, nama kreator, jumlah tayangan dan suka, transkrip, teks di layar, dan hingga {n} gambar akan dikirim ke Anthropic lewat {provider} ({model}). Transkripsi berjalan di komputer ini.",
        "The caption, creator name, public counts, transcript, on-screen text and up to {n} frames will be sent to Anthropic through {provider} ({model}). Transcription runs on this computer.",
    ),
    "language": ("Bahasa", "Language"),
    "follow_up": ("Tanyakan hal lain tentang postingan ini", "Ask something else about this post"),
    "send": ("Tanya", "Ask"),
    "retry": ("Coba lagi", "Try again"),
    "upload_instead": ("Unggah video", "Upload a video"),
    "new_post": ("Postingan baru", "New post"),
    "refresh": ("Ambil ulang", "Get again"),
    "delete": ("Hapus materi", "Delete material"),
    "delete_confirm": (
        "Hapus video, bukti, dan semua jawaban, juga dari riwayat Anda dan bagi teman yang Anda bagikan? Ini tidak dapat dibatalkan.",
        "Delete the video, evidence and all answers, also from your history and for friends you shared it with? This cannot be undone.",
    ),
    "cancel": ("Batal", "Cancel"),
    "export": ("Unduh", "Download"),
    "all_evidence": ("Semua bukti", "All evidence"),
    "choose_evidence": ("Pilih rujukan untuk melihat asalnya.", "Select a reference to see where it comes from."),
    "more_references": ("Tampilkan {n} rujukan lain", "Show {n} more references"),
    "back_to_report": ("Kembali ke laporan", "Back to the report"),
    "details": ("Rincian", "Details"),
    "no_video": ("Video ini tidak dapat diputar di browser.", "This video cannot be played in the browser."),
    "open_post": ("Buka di {platform}", "Open on {platform}"),
    "server_gone": (
        "Aplikasi tidak merespons. Pastikan masih berjalan di terminal, lalu muat ulang halaman ini.",
        "The app is not responding. Check that it is still running in the terminal, then reload this page.",
    ),
}


def describe_as_hosted():
    """On a hosted site, work happens on the site's server and not on the visitor's computer."""
    for key, (indonesian, english) in TEXT.items():
        TEXT[key] = (indonesian.replace("komputer ini", "server situs ini"), english.replace("this computer", "this site's server"))


def one_line(value):
    """A short name typed by a user, without line breaks or invisible characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())


def t(key, language, **values):
    return TEXT[key][0 if language == "id" else 1].format(**values)


def problem(error, language):
    key = error.code if error.code in TEXT else "unexpected"
    return t(key, language, detail=error.detail)
