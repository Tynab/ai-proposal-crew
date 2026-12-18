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
├── proxy/Caddyfile        # Reverse proxy, cổng duy nhất mở ra ngoài
├── docker-compose.yml     # PostgreSQL + backend + frontend + proxy
└── .github/               # CI và Dependabot
```

Trình duyệt chỉ gọi proxy Caddy. Caddy chuyển tới frontend, frontend chuyển tiếp `/api/backend/*` tới backend, nên không cần mở CORS khi chạy bằng Docker. Backend và PostgreSQL không mở cổng ra máy host.

## Chạy nhanh bằng Docker

```bash
cp .env.example .env
# Điền OPENAI_API_KEY, DB_PASS và JWT_SECRET (tạo bằng lệnh ghi trong .env.example)
docker compose up -d --build
```

- Giao diện: http://localhost:3000
- Kiểm tra sức khỏe: http://localhost:3000/api/backend/health

Compose chạy ở `ENVIRONMENT=production`: backend từ chối khởi động nếu `JWT_SECRET` còn là giá trị mẫu hoặc yếu, và tắt `/docs`, `/openapi.json`. Muốn xem Swagger khi phát triển, đặt `ENVIRONMENT=development` rồi mở http://localhost:3000/api/backend/docs.

Muốn gọi thẳng backend để gỡ lỗi, tạo `docker-compose.override.yml` (không commit) chỉ mở cổng trên máy mình:

```yaml
services:
  backend:
    ports: ["127.0.0.1:8000:8000"]
```

## Chạy thủ công để phát triển

Cần Python 3.11 đến 3.13, Node.js 22 và PostgreSQL (hoặc SQLite cho thử nhanh).

**Backend**

```bash
cd ai-proposal-crew-be
python -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt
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
| `ENVIRONMENT` | `development` (Compose: `production`) | `production` tắt `/docs`, `/openapi.json` và từ chối khởi động nếu `JWT_SECRET` yếu |
| `DATABASE_DRIVER` | `postgresql+asyncpg` | Đặt `sqlite+aiosqlite` để dùng file `DATABASE_PATH` |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASS`, `DATABASE` | | Kết nối PostgreSQL |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | `gpt-4o-mini` | Mô hình cho cả bốn agent |
| `OPENAI_TIMEOUT_SECONDS` | `120` | Thời gian chờ tối đa mỗi lần gọi mô hình |
| `JWT_SECRET` | | Khóa ký token. Ở production phải dài ít nhất 32 ký tự, không phải giá trị mẫu, đủ ngẫu nhiên |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Thời hạn phiên đăng nhập (tối đa 7 ngày) |
| `REGISTRATION_ENABLED` | `true` | Tắt để không cho đăng ký tài khoản mới |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_SECONDS` | `10`, `300` | Đăng nhập sai tối đa theo cặp email + IP và theo IP |
| `LOGIN_EMAIL_MAX_ATTEMPTS` | `50` | Đăng nhập sai tối đa theo riêng email, cao hơn để người lạ khó khóa tài khoản của bạn |
| `REGISTER_MAX_ATTEMPTS`, `REGISTER_WINDOW_SECONDS` | `10`, `3600` | Số lần đăng ký tối đa theo IP |
| `MAX_CONCURRENT_JOBS` | `2` | Số proposal được chạy Crew cùng lúc |
| `MAX_ACTIVE_JOBS_PER_USER` | `2` | Số proposal đang chờ hoặc đang chạy tối đa của một người |
| `MAX_RUNS_PER_USER_PER_DAY` | `30` | Số lần chạy Crew tối đa của một người trong 24 giờ |
| `MAX_QUEUED_JOBS` | `50` | Hàng đợi chung, quá thì trả 503 |
| `JOB_TIMEOUT_SECONDS` | `1800` | Một lượt chạy quá thời gian này bị đánh dấu lỗi |
| `JOB_HEARTBEAT_SECONDS` | `30` | Job đang chạy cập nhật nhịp tim; job im lặng quá 4 nhịp (ít nhất 2 phút) bị coi là chết |
| `AGENT_MAX_ITERATIONS` | `8` | Số vòng suy luận tối đa của mỗi agent |
| `MAX_REQUEST_BYTES` | `256000` | Kích thước tối đa của nội dung gửi lên |
| `PASSWORD_HASH_CONCURRENCY` | `4` | Số lần băm mật khẩu chạy song song |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxy được tin để lấy IP thật từ `X-Forwarded-For` (uvicorn đọc). Compose đặt `*` vì backend chỉ nhận kết nối nội bộ sau Caddy |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | Origin được phép gọi API trực tiếp (CORS, không gửi cookie) |

Frontend chỉ có `BACKEND_INTERNAL_URL`. Biến này được đọc **lúc build**, nên đổi xong phải build lại.

## API

Mọi endpoint dưới `/api/v1`, trừ đăng ký và đăng nhập, cần header `Authorization: Bearer <token>`.

| Phương thức | Đường dẫn | Mô tả |
|---|---|---|
| POST | `/auth/register` | Tạo tài khoản, trả token |
| POST | `/auth/login` | Đăng nhập, trả token |
| POST | `/auth/logout` | Đăng xuất mọi phiên: mọi token đã cấp hết hiệu lực |
| GET | `/auth/me` | Thông tin người đang đăng nhập |
| POST | `/proposals` | Tạo proposal. `auto_run=true` chạy Crew ngay, `false` tạo bản nháp |
| GET | `/proposals?limit=20&offset=0` | Danh sách proposal của bạn, mới nhất trước, có phân trang |
| GET | `/proposals/stats` | Số proposal theo trạng thái |
| GET | `/proposals/{id}` | Chi tiết và kết quả từng bước |
| POST | `/proposals/{id}/run` | Chạy bản nháp, hoặc chạy lại proposal đã xong hay bị lỗi |

Trạng thái: `draft` → `queued` → `running` → `completed` hoặc `failed`. Trường `current_step` (0 đến 4) cho biết đã có bao nhiêu agent làm xong.

Khi vượt giới hạn, API trả `429` (quá số job của bạn) hoặc `503` (hàng đợi chung đầy), kèm header `Retry-After`.

## Kiểm thử

```bash
cd ai-proposal-crew-be && ruff check . && pytest -q
cd ai-proposal-crew-fe && npm run lint && npm run typecheck && npm test && npm run build
```

Test backend mặc định dùng SQLite tạm. Đặt các biến `DATABASE_DRIVER=postgresql+asyncpg`, `DB_HOST`, `DB_USER`, `DB_PASS`, `DATABASE` để chạy trên PostgreSQL. Test không gọi OpenAI.

CI trên GitHub Actions chạy backend với Python 3.11, 3.12, 3.13 (SQLite) và PostgreSQL 17, frontend (lint, typecheck, test, build), kiểm tra lỗ hổng (`pip-audit`, `npm audit`) và một lượt `docker compose up` thật: đăng ký và tạo proposal qua proxy, kiểm tra backend không lộ cổng và `X-Forwarded-For` giả không lách được giới hạn đăng nhập.

## Phiên bản phụ thuộc

- Python: `requirements.in` và `requirements-dev.in` ghi khoảng phiên bản. `requirements.txt` và `requirements-dev.txt` là file khóa có hash, được Docker và CI cài đúng từng phiên bản. Sau khi sửa file `.in`, tạo lại file khóa bằng [uv](https://docs.astral.sh/uv/):

  ```bash
  cd ai-proposal-crew-be
  uv pip compile requirements.in --universal --python-version 3.11 --generate-hashes -o requirements.txt
  uv pip compile requirements-dev.in --universal --python-version 3.11 --generate-hashes -o requirements-dev.txt
  ```

  Thêm `--upgrade` để nâng mọi gói lên bản mới nhất trong khoảng cho phép.
- Node: `package-lock.json`.
- Docker image và GitHub Actions được ghim theo digest hoặc SHA. Dependabot mở PR hằng tuần: bản nhỏ gom chung một PR, mỗi bản nâng lớn một PR riêng.

## Lưu ý vận hành

- Crew chạy ngay trong tiến trình API, tối đa `MAX_CONCURRENT_JOBS` lượt cùng lúc. Nên giữ **một** worker uvicorn (như Dockerfile). Job đang chạy cập nhật nhịp tim vào database; khi API khởi động lại, job không còn nhịp tim bị đánh dấu lỗi để bạn bấm Chạy lại, còn job đang chờ được chạy tiếp. Nếu chạy nhiều tiến trình, các giới hạn đồng thời và hàng đợi trong bộ nhớ chỉ tính riêng từng tiến trình; muốn mở rộng thật sự cần một hàng đợi riêng như Redis hoặc Celery.
- Giới hạn đăng nhập và đăng ký được giữ trong bộ nhớ của tiến trình, nên reset khi khởi động lại. Giới hạn job (theo người và theo ngày) nằm trong database nên vẫn giữ.
- IP dùng cho giới hạn lấy từ `X-Forwarded-For` do Caddy đặt lại. Nếu thêm proxy hoặc load balancer phía trước Caddy, khai báo nó trong `proxy/Caddyfile` (`trusted_proxies`), nếu không mọi người sẽ dùng chung một IP.
- Token nằm trong `localStorage` của trình duyệt. Trang có Content-Security-Policy chặn tải tài nguyên từ nơi khác, và Markdown do mô hình viết không hiển thị ảnh. Nút Đăng xuất thu hồi mọi phiên của tài khoản.
- Nội dung đang soạn trong form được giữ trong tab (`sessionStorage`), nên không mất khi phiên hết hạn giữa chừng. Đăng xuất sẽ xóa nó.
- Lỗi hiển thị cho người dùng là thông báo chung theo loại lỗi. Chi tiết đầy đủ nằm trong log của backend.

## Migration database

Lược đồ do [Alembic](https://alembic.sqlalchemy.org/) quản lý. Backend tự chạy `upgrade head` lúc khởi động (trên PostgreSQL có khóa để nhiều tiến trình không chạy cùng lúc). Database tạo bằng phiên bản cũ (trước khi có migration) được nâng cấp tự động. Khi đổi model:

```bash
cd ai-proposal-crew-be
alembic revision --autogenerate -m "mo ta thay doi"   # rồi đọc lại file sinh ra trong migrations/versions
alembic upgrade head
```
