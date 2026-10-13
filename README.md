# Child Game

这是一个双人手指数字游戏的规则、状态图与最优策略求解项目。项目可以从初始局面生成所有可达状态，判断局面的胜、负、和，并为每个局面选择最优下一步。

## 当前进展

- 已实现完整游戏规则与状态转换。
- 已实现状态规范化、编码和广度优先构图。
- 已实现胜、负、和局面求解。
- 已实现最优策略提取和策略对局演示。
- 本地已有完整 graph 和 policy 产物；它们体积较大，保存在 `.artifacts/` 中，不提交到 Git。

在当前规则下，双方都采用最优策略时，初始局面对先手是负局。

## 文件说明

- `game.py`：游戏状态、规则和合法下一步。
- `graph_build.py`：生成并保存可达状态图。
- `solver.py`：求解各状态的胜、负、和结果。
- `ai.py`：提取、读取和演示最优策略。
- `tablebase_io.py`：保存和加载 graph/policy 文件。
- `tests/`：自动化测试。

## 环境与测试

建议使用 Python 3.10 或更高版本。

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
```

## 快速使用

生成一个小规模状态图：

```powershell
python graph_build.py --max-states 10000 --store-graph --save-graph .artifacts/graph_10k.pkl
```

根据状态图生成策略：

```powershell
python ai.py --load-graph .artifacts/graph_10k.pkl --save-policy .artifacts/policy_10k.pkl
```

读取已有的完整策略并演示双方对局：

```powershell
python ai.py --load-policy .artifacts/policy_full.pkl --demo-game --demo-steps 100
```

完整状态图和策略会占用较多内存与磁盘空间。建议先使用 `--max-states` 进行小规模测试，再决定是否重新生成完整数据。

## 后续方向

下一步可以为策略补充可读的动作说明，并制作一个玩家可以直接操作的命令行或图形界面。
