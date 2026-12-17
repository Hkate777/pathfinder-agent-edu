# 留出集说明（held_out.json）

- **状态**：已冻结，`held_out.hash` 记录 SHA-256；修改 `held_out.json` 会让隔离门禁失败。
- **规模**：60 例（目标 ≥100；在补齐前不得对外宣称「达到 100 例留出集」）。
- **来源**：项目作者编写的综合题，**非真实学生资料，未经教师独立标注、无 Cohen's κ**。
- **用途**：仅作为相对开发集（`samples/` 与 6 条规则同源）的**泛化信号**。它不能证明产品有效性，也不能替代真实课堂验证。
- **覆盖**：正确答案、首步概念错误、末步算术错误、一元一次方程、分配律展开、分数运算。
- **隔离**：`scripts/check_data_isolation.py` 校验 `dev ∩ held_out = ∅`、challenge 与 KB 练习题不泄漏，并检查冻结后是否被改动。
- **生成**：`python scripts/generate_held_out.py`（仅在明确决定重建留出集时运行，随后需重新 `--freeze`）。

## 评测命令

```bash
python eval.py --set held_out                    # 离线基线 + 冻结留出集
python eval.py --set held_out --no-hint          # 消融诊断 hint 回灌
python scripts/check_data_isolation.py           # 门禁：应在 0
```

报告头部会打印 provider、模式、hint 策略、日期、数据 hash 和样本量；`--save` 写入 `traces/` 时一并保存。
