# 本地运行与验证

## 环境

- Python 3.11+，依赖在 `requirements.txt`；语义检索可选依赖见 `pyproject.toml` 的 `semantic` extra。
- `cp .env.example .env`，按需填模型端点与密钥；`.env` 永不提交。
- 默认 `PATHFINDER_OFFLINE=1`：离线规则基线，零成本、零网络，输出标注 `offline-rule-baseline`。

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m streamlit run app.py --server.address 127.0.0.1
```

## 三种诊断模式

| 模式 | 配置 | 说明 |
|---|---|---|
| 离线基线 | `PATHFINDER_OFFLINE=1` | 确定性哈希检索 + SymPy 判分，历史数字可比 |
| 在线诊断 + 本地检索 | `EMBEDDING_MODE=local-st` | 端点无 `/embeddings` 时的混合模式，中文题可检索；报告必须标注混合 |
| 全在线 | `EMBEDDING_MODE=api` | 聊天与 embedding 都走配置的兼容端点 |

## 多用户开关

```bash
PATHFINDER_AUTH=1
STUDENT_PIN=...
TEACHER_PIN=...
PATHFINDER_STUDENT_ID=student-01
```

开启后：学生只能看自己的记录；教师页按角色过滤；未登录显示 PIN 入口；访客无法改别人 `student_id`。这是本机 PIN 门，不是 SSO。

## 验收命令

```bash
python -m unittest discover -s tests              # 105 项（语义依赖缺失时跳过 4 项）
python eval.py --set samples
python eval.py --set challenge
python eval.py --set held_out
python scripts/check_data_isolation.py
python -m compileall -q .
```

`held_out.json` 已冻结；任何对它的修改都会被隔离门禁拒绝。重新生成需显式运行 `scripts/generate_held_out.py` 并再次 `--freeze`，同时更新文档中的 hash 说明。

## 数据库

SQLite 文件默认 `data/pathfinder.db`，连接开启 WAL、`busy_timeout` 与外键。`init_db()` 通过 `user_version` 执行增量迁移，旧库可直接打开。`scripts/purge_uploads.py` 可按 TTL 清理孤儿照片。
