# SHARE 扫描修复助手 | S100 · S20

**[下载 Windows 免安装版](https://github.com/Zeddddd/SHARE-Scan-Repair/releases/latest/download/ScanRepair-Windows.zip)** · [查看版本说明](https://github.com/Zeddddd/SHARE-Scan-Repair/releases/latest)

如果 SHARE S100 或 S20 扫描意外中断，导入时提示“无效点云”，可先检查项目中是否留下两份 `.bag.active` 文件。这个工具会尝试重建索引，生成独立副本和修复报告，原始文件保持不变。

**支持 SHARE S100 和 S20。** 工具在 Windows 本地运行，无需登录或联网，由独立开发者维护。两种设备的修复副本都需要在官方软件中另行验证。

## 快速使用

1. 下载并解压 `ScanRepair-Windows.zip`，运行 `ScanRepair.exe`。程序未做代码签名。可在解压目录使用 PowerShell 运行 `Get-FileHash .\ScanRepair.exe -Algorithm SHA256`，与 `SHA256SUMS.txt` 核对。
2. 确认采集已停止、文件已复制完毕。选择直接包含 `project_info.json` 的单次扫描目录，点击 **检查项目**。
3. 在原目录之外选择输出位置，按提示预留空间，点击 **生成修复副本**。
4. 点击 **打开结果目录**，查看修复报告中的雷达记录数、照片数、尾部舍弃字节和轨迹时间差。只用副本尝试导入，检查轨迹及点云质量。

## 项目目录示例

~~~text
单次扫描目录/
├── project_info.json
├── all_….bag.active
└── info/
    └── info_….bag.active
~~~

## 兼容性

| 设备或数据类型 | 雷达通道 | 验证范围 |
| --- | --- | --- |
| S100 | /lidar_packets | 真实中断项目已在旧版验证，新版有模拟回归测试 |
| S20 | /livox/lidar | 用户已确认可用。另用正常扫描副本模拟中断，恢复后各通道消息数与原包一致 |
| 其他型号 | 上述通道之一 | 可尝试，尚未验证 |

初检会核对目录、包头和首块压缩方式。修复时主包须包含上述两种雷达通道中的一种，均无或两者都有时停止。仅按记录通道统计，不解析点云载荷。未知相机通道保留原计数。时长为主包首尾消息的时间差，可能包含准备和收尾阶段，与设备显示的作业时长存在差异。

## 支持范围

从 v1.1.0 起，程序按文件格式和雷达通道判断兼容性，型号字段缺失也可检查。项目须明确标记为未完成，根目录有唯一的 `all_*.bag.active`，info 目录有唯一的 `info_*.bag.active`。两者均须为未压缩的 ROS BAG 2.0，索引位置为零。单个数据块上限为 512 MiB。

程序重建消息索引、连接表和分块目录，回读文件头和目录，按主包重新统计记录时长和照片数，并将副本标记为已完成。已有点云和其他配套文件随副本保留。遇到可识别的末尾截断时，仅保留完整记录。部分异常会中止处理。

- 正常项目自动跳过。遇到 .bag 与 .bag.active 并存时会停止。请在独立副本中核实文件来源，保留原件。
- 如果任务失败，输出目录中可能保留 partial 文件夹。不要将它作为已修复项目导入。
- 无法恢复未写入的数据、缺失的轨迹、设备日志或厂商签名，也不生成 PCD、LAS 或重新解算。索引校验通过不能保证官方软件接受项目或测量精度合格。

## 隐私

程序没有上传功能。修复报告省略源路径、项目名、设备编号和原始话题名。**修复副本仍保留原始影像、位置和设备信息。** 请勿将副本、报错截图或真实数据提交到仓库。

## 运行源码与测试

在 Windows 上使用 Python 3.12 和自带的 Tkinter。源码与 ICO 放在同一目录。测试只在临时目录构造模拟记录。

~~~powershell
python ScanRepair.py
python -m unittest -v
~~~

## 构建单文件程序

~~~powershell
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --name ScanRepair --onefile --windowed --noupx --clean --icon ScanRepair.ico --add-data "ScanRepair.ico;." ScanRepair.py
~~~

生成文件位于 dist 目录。只发布经过检查的程序，避免共享构建日志、打包配置及本机路径。

## 许可证

本仓库的原创代码采用 [GNU GPL 第 3 版](LICENSE)（GPL-3.0-only）。第三方组件和素材保留各自的许可。
