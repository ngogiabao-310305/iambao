# Pink Forest Cyberpunk — setup

## Tạo repository mới trên Windows

Giữ bản ZIP gốc làm backup. Tạo repo Public `iambao` trống, không khởi tạo README, gitignore hoặc license. Giải nén bản clean vào thư mục mới, mở Terminal PowerShell tại thư mục chứa README.md.

```powershell
git init -b main
git add .
git commit -m "Initial Pink Forest Cyberpunk portfolio"
git remote add origin https://github.com/ngogiabao-310305/iambao.git
git push -u origin main
```

Mở [Actions](https://github.com/ngogiabao-310305/iambao/actions), chọn **Update GitHub profile data → Run workflow → main → Run workflow**. Workflow chạy mỗi 12 giờ và kiểm thử trước khi cập nhật. Không cần token riêng, Docker hoặc Python cục bộ để push. Nếu workflow bị giới hạn quyền ghi, kiểm tra Settings → Actions → General và chính sách của repo.

## Dữ liệu và thiết kế

- Snapshot ban đầu lấy nguyên từ ZIP được cung cấp (02/12/2026 16:03 UTC), trước khi reset repo. Workflow lấy lại dữ liệu thật ngay khi chạy. Số contributions có thể thay đổi sau khi xóa repo.
- PUBLIC REPOS lấy `public_repos` của GitHub API, gồm các repo công khai thuộc tài khoản (kể cả fork). REPO STARS và tỷ lệ ngôn ngữ chỉ tính repo công khai sở hữu, không phải fork. Tỷ lệ ngôn ngữ dựa trên số byte mã nguồn, không đo kỹ năng.
- Không hiển thị Language history; vẫn lưu lịch sử đã quan sát trong `data/language-history.json`. Không suy đoán dữ liệu từ repo đã xóa hoặc private.
- SVG động nằm trong `assets/generated/`. Tên file chứa SHA-256 rút gọn của nội dung để đổi URL khi số liệu hoặc thiết kế thay đổi. Workflow cập nhật README và xóa đúng các SVG sinh tự động cũ. Nếu dữ liệu không đổi, không tạo commit.
- Hero dùng ảnh núi rừng AI tạo, nhúng nội bộ. Logo ngôn ngữ từ Devicon, xem `assets/icons/README.md` và `LICENSE.txt`. Catalog bổ sung được ghim commit cố định, không có logo phù hợp thì dùng biểu tượng code trung tính.
- SVG có animation CSS và chế độ giảm chuyển động; hiển thị phụ thuộc trình duyệt/GitHub.

## Bảo trì

Chạy `python -m unittest discover -s tests -v` từ thư mục gốc nếu máy có Python. Trước mỗi lần chỉnh sửa sau khi đã push, chạy `git pull --ff-only origin main`. Nếu push bị từ chối vì workflow vừa tạo commit mới, đồng bộ bằng rebase; không force push.
