# 专辑元数据批量修改工具

本地图形化小工具：批量查看和修改专辑文件夹内歌曲的元数据（标签）。

## 功能

- 扫描文件夹，表格列出所有 FLAC / M4A / MP4 音频及其**原有元数据**
- **批量修改**：多选文件，按字段写入（标题 / 艺术家 / 专辑 / 专辑艺术家 / 曲目号 / 碟号 / 年代 / 流派 / 作曲）
- **单独修改**：双击任意行，编辑该文件的全部字段
- **封面管理**：批量嵌入 / 移除专辑封面（jpg / png）
- **可选重命名**：按标签模板重命名，如 `{track:02d} - {title}`
- **安全**：扫描时自动快照，一键撤销恢复（标签 / 封面 / 文件名）

## 使用方法

### Windows 直接运行（推荐）

双击 `启动工具.bat` 即可，无需安装 Python 依赖（`lib/` 已内置 mutagen 库）。

### 手动运行

```bash
pip install mutagen
python album_tagger_gui.py
```

## 操作流程

1. 选择专辑文件夹 → 点「扫描」
2. 表格中 **Ctrl/Shift 多选** 行进行批量操作；**双击** 任意行单独编辑
3. 批量栏：选字段 → 填值 → 「应用到选中」（值为空 = 清空该字段）
4. 封面 / 重命名按钮在批量栏第二行
5. 任何修改都可点「↩ 撤销」恢复为导入时的状态

## 支持的文件格式

| 格式 | 标签标准 |
|---|---|
| `.flac` | Vorbis Comments |
| `.m4a` / `.mp4` | MP4 atoms (iTunes 风格) |

## 项目结构

```
album-tagger/
├── album_tagger_core.py   # 核心逻辑（扫描/读写标签/封面/快照撤销）
├── album_tagger_gui.py    # tkinter 图形界面
├── selftest.py            # 自测脚本（python selftest.py）
├── 启动工具.bat           # Windows 启动器
└── lib/                   # 内置 mutagen 库
```

## 技术说明

- Python 3.9+，标准库 tkinter
- 标签读写基于 [mutagen](https://mutagen.readthedocs.io/)（MIT License）
- 写操作在后台线程执行，界面不卡顿；损坏文件会在表格中标记并跳过
