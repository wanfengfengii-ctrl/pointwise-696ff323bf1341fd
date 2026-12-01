# 社区易读手册校样台

社区工作坊用网页整理分节短稿，补充领读提示，签存可复领的固定印样。运行需要 Python 3.11 和随标准库提供的 SQLite。

```sh
python3 -B -m proof.pages init --db workshop.sqlite3
python3 -B -m proof.pages serve --db workshop.sqlite3 --port 8000
```

浏览器打开 `http://127.0.0.1:8000/`。首页可录入新节或打开样例。正文节演示换句和撤回，练习节保有两个独立的同文句，空节可查阅。重新运行初始化只补齐缺失的样例节。服务绑定本机回环地址，供同一工作坊的受信任使用者操作。

## 网页入口

| 办理 | 入口 | 表单字段 |
| --- | --- | --- |
| I1 导入 | `POST /sections` | `manual`、`section`、`text` |
| I2 开样 | `GET /sections/{manual}/{section}` 或 `GET /proofs/{number}` | 无 |
| I3 换句 | 节页面下 `POST /replace` | `proof`、`start`、`end`、`text` |
| I4 补注 | 节页面下 `POST /annotate` | `proof`、`choice`、`text` |
| I5 撤回 | 节页面下 `POST /withdraw` | `replacement` |
| I6 重新定位 | 节页面下 `POST /relocate` | `proof`、`annotation`、`choice` |
| I7 签样 | 节页面下 `POST /seal` | `proof` |
| I8 领取 | `GET /editions/{number}` 或 `GET /editions/{number}/print` | 无 |

节页面下的操作使用完整路径，如 `/sections/workshop/reading/annotate`。表单使用 UTF-8 `application/x-www-form-urlencoded`。册号和节号各用 1–48 个 ASCII 字母、数字、下划线或连字符，首字符为字母或数字。初稿与替换文本每行一句，空文本可登记空节或删除选中的句组。空白行或空白补注返回 400。未知编号返回 404。重复登记、失效换句范围、无法办理的撤回、失效重定位或不合格签样返回 409。创建类成功操作返回 201，撤回与重新定位返回 200。受理回页通过 `receipt` 显示原单或修订号和实际结果。

校样代次在正文或校改状态变化后推进，同代次共用固定校样号。句次选择由原句身份确定。空位依赖原来依次相邻的两句或一侧的节边界，空节不提供选择。旧页可以提交仍适用的选择。失去目标的真实旧选择会连同意见入待定位区。重新定位沿用原单号、原出处和受理顺序。已落稿补注按正文位置展示，同位按原受理顺序排列。

换句可从仍适用的旧页办理。撤回非空替换时，当前稿须仍含完整连续的替换句组。撤回删除时，原来围住被删句组的两侧须仍构成同一空位，整节删除则须仍为空节。后续换句覆盖了恢复位置时，可以先处理造成冲突的换句。已在其他位置生效的修订继续保留。换句和撤回会重新核对已落稿意见，并一起提交正文与校改去向。待定位意见由校对员明确重新定位。

签样要求当前开样、非空正文且无待定位原单。签样保存当时的句序、补注顺序和出处。同一签样号经取件或打印入口均读取同一固定内容。Python 调用方可用 `proof.compose` 打开结构化校样，并用 `edition.readback.read_sealed_edition` 读取结构化印样。`revision.commit` 提供数据库初始化与连接入口。`schema.sql` 初始化 SQLite 表，`samples/workshop.json` 提供确定性样例。

## 回归和演示

```sh
python3 -B check_project.py
python3 -B workshop_demo.py
```

控制台提供 `check_project.py`，运行 `tests` 的完整 unittest 套件。开发者也可直接用 `python3 -B -m unittest discover -s tests -t .`。回归和演示各自使用临时数据库及本机随机空闲端口。演示从 A、B、C、D 的中文样例开始，实际提交两笔校改并签样，随后撤回换句，核对待定位原单、D 后的补注和不变的旧印样。
