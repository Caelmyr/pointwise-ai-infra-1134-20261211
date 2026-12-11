# CueGrid

## 本地 Python 3.11

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -q
python3 -m cuegrid demo
python3 -m cuegrid bench --ticks 2400 --rounds 5
python3 -m cuegrid fuzz --rounds 300 --seed 1630
```

CueGrid 管纸偶台的节目带、补光电路复检、放映草稿和实际交给放映台的灰度条。`demo` 自建临时库，演示四拍正常放映。平时可为自己的工作台指定数据库并启动服务。

```sh
python3 -m cuegrid --db shop.sqlite3 load arrival examples/routine.cg1 --cuts byte
python3 -m cuegrid --db shop.sqlite3 survey examples/survey.json
python3 -m cuegrid --db shop.sqlite3 prepare first examples/routine.json
python3 -m cuegrid --db shop.sqlite3 draft first
python3 -m cuegrid --db shop.sqlite3 mount first
python3 -m cuegrid --db shop.sqlite3 play first --pgm-out arrival.pgm
python3 -m cuegrid --db shop.sqlite3 serve --port 23190
```

`--pgm-out` 使用新文件名。`routes` 或 `GET /routes` 列出入口。`POST /load` 使用 `scene` 和 `chunks`，每片采用 Base64。CG1 与 CG2 共用同一入口：`--cuts`/`chunks` 可以在任意字节边界切开并夹带空片，拍码横跨字节也按整带物理位地址记录证据。CG2 的结构、填充或 CRC 错误会被整卷拒绝，不写入归档。`GET /play/{draft}` 返回可直接提取的 PGM 及校验值，条带一拍一列，未接电路和节目空拍都是零亮度列。返回的 `transport` 信息列出读取方式，便于对照不同切分。B 是基本光，F 是漫射补光，S 是聚光，`-` 为空拍。每柜可接 B 加一个补光电路；`mount` 会复检当前调查，补光撤下后未签发的草稿不能交付，已签发条带仍可原样读回。参见 [控制格式](docs/SPEC.md) 与 [持久化工作流](docs/DESIGN.md)。

## 可选单容器运行

```sh
docker compose up --build
```

服务在 `127.0.0.1:23190`，数据库在 `cuegrid-data` 卷。
