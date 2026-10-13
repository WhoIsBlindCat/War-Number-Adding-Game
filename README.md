# War-Number-Adding-Game

这是一个双人手指数字游戏的规则、状态图与最优策略求解项目。项目可以从初始局面生成所有可达状态，判断局面的胜、负、和，并为每个局面选择最优下一步。

## 当前进展

- 已实现完整游戏规则与状态转换。
- 已实现状态规范化、编码和广度优先构图。
- 已实现胜、负、和局面求解。
- 已实现最优策略提取和策略对局演示。
- 已实现本地双人命令行游戏和可读动作说明。
- 已实现最佳行动、终局距离及后续最佳变化提示。
- 已实现终局摘要和逐手悔棋。
- 本地已有完整 graph 和 policy 产物；它们体积较大，保存在 `.artifacts/` 中，不提交到 Git。

在当前规则下，双方都采用最优策略时，初始局面对先手是负局。

## 文件说明

- `game.py`：游戏状态、规则和合法下一步。
- `graph_build.py`：生成并保存可达状态图。
- `solver.py`：求解各状态的胜、负、和结果。
- `ai.py`：提取、读取和演示最优策略。
- `play.py`：运行本地双人命令行游戏。
- `policy_advisor.py`：把 policy 映射为可读动作和最佳变化线。
- `tablebase_io.py`：保存和加载 graph/policy 文件。
- `tests/`：自动化测试。

## 环境与测试

建议使用 Python 3.10 或更高版本。

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
```

## 快速使用

直接开始一局本地双人游戏：

```powershell
python play.py
```

每回合显示当前玩家的最佳行动（需要本地完整 policy）：

```powershell
python play.py --advice
```

在最佳行动之后，再显示双方最优应对的后续 4 手：

```powershell
python play.py --advice --line 4
```

### 游戏操作

- 输入操作前的数字执行对应动作。
- 输入 `z` 返回上一局面，可以连续回退多手。
- 输入 `q` 退出当前游戏。
- 当前玩家拥有数字 `3` 时，会额外出现两项自己碰自己的操作。
- 普通操作按“左碰右、左碰左、右碰右、右碰左”的顺序显示。

局面按照双方玩家面对面的方向显示，因此对方一行按“右手、左手”排列。终局会显示胜方、最终局面和获胜理由。

### 策略提示

`--advice` 会显示当前局面的结果和最佳行动。必胜或必败局面还会显示终局距离，其中一“手”表示一名玩家完成一次操作：

- 必胜：最短多少手可以制胜。
- 必败：最优防守下最长多少手后落败。
- 可守和：双方最优行动下可以避免落败，实际变化可能进入循环。

`--line N` 表示采用当前建议以后，再显示双方最优应对的后续 `N` 手，必须和 `--advice` 一起使用。策略提示默认读取 `.artifacts/policy_full.pkl`，也可以指定其他策略文件：

```powershell
python play.py --advice --policy .artifacts/policy_full.pkl
```

## 生成数据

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

- 根据视频项目需要调整命令行输出和演示流程。
- 如有需要，结合完整 graph 增加次优行动排名。
- 暂不制作完整图形界面。
