# Pathfinder AI · 错题诊断与复习路径

> 定位「哪一步的思路断了」，而不是直接给答案。学生提交题目与作答步骤，系统给出可引用的断点、独立 CAS 判分、课程知识点、分级练习和 7 天复习路径；读不清就要求重拍，匹配不到就标记未映射，做对了就明确说做对了。

## 快速开始

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests

python -m streamlit run app.py --server.address 127.0.0.1
```

无密钥时默认离线规则基线（界面会标注）。需要语义检索时安装可选依赖：

```bash
python -m pip install -e ".[semantic]"
```

配置见 `.env.example`。多用户场景建议开启 `PATHFINDER_AUTH=1` 并设置 `STUDENT_PIN` / `TEACHER_PIN`。

## 架构

| 模块 | 职责 |
|---|---|
| `vision.py` | 照片转录（需要视觉模型）；失败即要求重拍 |
| `llm.py` | Provider 抽象：在线兼容端点 / 离线规则 / 混合模式（在线诊断 + 本地检索） |
| `verifier.py` | SymPy 逐步判分：`pass` / `fail` / `unknown`，判不了就说不知道 |
| `diagnose.py` | 主链路：parse → diagnose → CAS 交叉印证 → ground → prescribe → schedule → store |
| `grounding.py` | matchers + embedding 两阶段知识点检索，低于阈值标 `unmapped` |
| `store.py` | SQLite：错题、复核（含批量/撤回）、班级名册导入、教师指定知识点、作答序列、幂等提交、掌握度、补救后再犯率 |
| `schedule.py` | 按验证过的掌握度与风险排序，生成第 1/3/7 天路径 |
| `app.py` / `ui.py` | 学生端与教师端工作台（复核队列支持批量处理与撤回，班级学情支持 CSV 名册导入） |

### 不变量（改动时不要破坏）

1. **诚实失败**：转录非 ok 直接短路；低于阈值不猜测；断点必须能引用原文；低置信转教师复核。
2. **CAS 独立证据**：模型指认某步而 SymPy 判 `pass` 时标记复核，不直接采信；`correct` 需要全部步骤被判 `pass`。
3. **正确不入账**：`status=correct` 不写 `mistakes`，不污染热力图、薄弱画像和补救后再犯率。
4. **取回而非生成**：练习来自课程题库，不由模型编题。
5. **provider 全程标注**：任何输出都带来源与模式，离线基线不冒充模型。

## 评估

```bash
python eval.py --set samples                    # 开发集：只验证接线
python eval.py --set challenge                  # 自建对抗集：泛化信号
python eval.py --set held_out                   # 冻结留出集（60 例，作者编写，未经教师标注）
python eval.py --set held_out --no-hint         # 消融诊断 hint 回灌
python scripts/check_data_isolation.py          # dev ∩ held_out = ∅ + 冻结校验
```

报告头部打印 provider、模式、hint 策略、日期、数据 hash 与样本量。`samples` 的 100% 是规则同源自证，**不得**当成准确率；`held_out` 数字只能视为泛化信号，不构成产品结论。说明见 [`evaluation/HELD_OUT.md`](evaluation/HELD_OUT.md)。

参考基线（本机离线实跑）：`samples` 错因 6/6、知识点 6/6、断步 6/6；`challenge` 错因 6/8、知识点 8/8、断步 6/8、路由 10/12。测试 105 项通过（4 项语义依赖缺失时跳过）。

### 掌握度与复核口径

- **补救后再犯率**（`remediation_relapse_rate`）取代旧的「重复错误率」。对每个知识点取窗口内首次验证通过（CAS `pass`）作为补救时刻，只统计其后的作答：分母为补救后作答次数，分子为其中再次失败的次数；从未通过过的知识点不计入。这样避免了「练得少反而分低」的反向激励，`unknown` 判分两端都排除。无补救后作答时界面显示「—」而非 0%。旧的 `repeat_error_rate` 仅保留供离线评测契约兼容，不再对外展示。
- **批量复核**：教师可在复核队列一次勾选至多 30 条共用同一意见与备注；已处理记录可一键撤回（同时清除教师指定的知识点，恢复为待处理）。批量写入单事务、全批校验、已复核行跳过。
- **班级名册**：班级学情页可粘贴 CSV（`student_id,class_id[,grade]`）批量导入，重复编号以最后一行为准，幂等且可跨班调整。

## 开发与提交

- 先补测试再改代码；涉及 `verifier.py`、`grounding.py`、`llm.py` 的口径变更必须附前后评测对照。
- 禁止提交 `.env`、`data/`、任何学生真实资料。
- 改 `store.py` schema 必须提供迁移并保持旧库可用。
- CI 跑测试、数据隔离门禁、密钥扫描与文档一致性检查。
