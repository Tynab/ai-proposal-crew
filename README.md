# ai-proposal-crew

**ProposalOps** biến một client brief thành proposal B2B hoàn chỉnh nhờ bốn AI agent (CrewAI + OpenAI) làm việc nối tiếp:

1. **Requirements Analyst** tách yêu cầu bắt buộc, giả định và câu hỏi cần làm rõ.
2. **Solution Architect** thiết kế giải pháp, workstream, mốc thời gian và phạm vi.
3. **Risk & Compliance Reviewer** chấm độ bao phủ, chỉ ra lỗ hổng và rủi ro.
4. **Proposal Writer** viết proposal Markdown bằng tiếng Việt hoặc tiếng Anh, không bịa giá, chứng chỉ hay case study.

Người dùng đăng ký tài khoản, tạo proposal, theo dõi tiến độ, xem kết quả từng bước rồi sao chép hoặc tải file `.md`.

## Cấu trúc

```
ai-proposal-crew/
├── ai-proposal-crew-be/   # FastAPI + SQLAlchemy async + CrewAI (package Python: app)
├── ai-proposal-crew-fe/   # Next.js 16 + React 19 (App Router)
├── docker-compose.yml     # PostgreSQL + backend + frontend
└── .github/               # CI và Dependabot
```

Trình duyệt chỉ gọi frontend. Frontend chuyển tiếp `/api/backend/*` tới backend, nên không cần mở CORS khi chạy bằng Docker.

## Chạy nhanh bằng Docker

```bash
cp .env.example .env
# Điền OPENAI_API_KEY, DB_PASS và JWT_SECRET (ít nhất 32 ký tự)
docker compose up -d --build
```

- Giao diện: http://localhost:3000
- API và tài liệu Swagger: http://localhost:8000/docs (tắt khi `ENVIRONMENT=production`)
- Kiểm tra sức khỏe: http://localhost:8000/api/health

## Chạy thủ công để phát triển

Cần Python 3.11 đến 3.13, Node.js 22 và PostgreSQL (hoặc SQLite cho thử nhanh).

**Backend**

```bash
cd ai-proposal-crew-be
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # muốn bỏ PostgreSQL: DATABASE_DRIVER=sqlite+aiosqlite
uvicorn app.main:app --reload --port 8000
```

**Frontend**

```bash
cd ai-proposal-crew-fe
npm ci
cp .env.example .env.local    # BACKEND_INTERNAL_URL=http://127.0.0.1:8000
npm run dev
```

## Biến môi trường chính (backend)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` tắt `/docs` và từ chối khởi động nếu `JWT_SECRET` yếu |
| `DATABASE_DRIVER` | `postgresql+asyncpg` | Đặt `sqlite+aiosqlite` để dùng file `DATABASE_PATH` |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASS`, `DATABASE` | | Kết nối PostgreSQL |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | `gpt-4o-mini` | Mô hình cho cả bốn agent |
| `OPENAI_TIMEOUT_SECONDS` | `120` | Thời gian chờ tối đa mỗi lần gọi mô hình |
| `JWT_SECRET` | | Khóa ký token, ít nhất 32 ký tự ở production |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Thời hạn phiên đăng nhập |
| `REGISTRATION_ENABLED` | `true` | Tắt để không cho đăng ký tài khoản mới |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_SECONDS` | `10`, `300` | Giới hạn đăng nhập sai theo IP và theo email |
| `MAX_CONCURRENT_JOBS` | `2` | Số proposal được chạy Crew cùng lúc |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | Origin được phép gọi API trực tiếp (CORS) |

Frontend chỉ có `BACKEND_INTERNAL_URL`. Biến này được đọc **lúc build**, nên đổi xong phải build lại.

## API

Mọi endpoint dưới `/api/v1`, trừ đăng ký và đăng nhập, cần header `Authorization: Bearer <token>`.

| Phương thức | Đường dẫn | Mô tả |
|---|---|---|
| POST | `/auth/register` | Tạo tài khoản, trả token |
| POST | `/auth/login` | Đăng nhập, trả token |
| GET | `/auth/me` | Thông tin người đang đăng nhập |
| POST | `/proposals` | Tạo proposal. `auto_run=true` chạy Crew ngay, `false` tạo bản nháp |
| GET | `/proposals?limit=20` | Danh sách proposal của bạn, mới nhất trước |
| GET | `/proposals/{id}` | Chi tiết và kết quả từng bước |
| POST | `/proposals/{id}/run` | Chạy bản nháp, hoặc chạy lại proposal đã xong hay bị lỗi |

Trạng thái: `draft` → `queued` → `running` → `completed` hoặc `failed`.

## Kiểm thử

```bash
cd ai-proposal-crew-be && ruff check . && pytest -q
cd ai-proposal-crew-fe && npm run lint && npm run typecheck && npm test && npm run build
```

Test backend mặc định dùng SQLite tạm. Đặt các biến `DATABASE_DRIVER=postgresql+asyncpg`, `DB_HOST`, `DB_USER`, `DB_PASS`, `DATABASE` để chạy trên PostgreSQL. Test không gọi OpenAI.

CI trên GitHub Actions chạy backend với Python 3.11, 3.12, 3.13 (SQLite) và PostgreSQL 17, frontend (lint, typecheck, test, build) và một lượt `docker compose up` thật để đăng ký và tạo proposal qua frontend.

## Lưu ý vận hành

- Crew chạy ngay trong tiến trình API. Hãy giữ **một** worker uvicorn (như Dockerfile). Khi API khởi động lại, proposal đang chạy dở được đánh dấu lỗi để bạn bấm Chạy lại.
- Giới hạn đăng nhập sai được giữ trong bộ nhớ của tiến trình, nên sẽ reset khi khởi động lại.
- Lỗi hiển thị cho người dùng đã được rút gọn và che khóa API. Chi tiết đầy đủ nằm trong log của backend.
- Bảng được tạo tự động lúc khởi động (`create_all`). Dự án chưa dùng công cụ migration.
