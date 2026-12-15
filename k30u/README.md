# K30U（cezanne / Redmi K30 Ultra）15000mAh 校准内核 + LXC/Docker

本目录是随内核仓库一起提供的项目产物；内核源码在仓库根目录。

- 内核分支：`lineage-24.0`
- 关键提交：`f7fe1458b073`（15000mAh 电池校准 + LXC/Docker 支持）
- 设备：Xiaomi Redmi K30 Ultra（`cezanne`，MT6885）
- Android：LineageOS 24.0 非官方版

## 内核改动

- **电池 15000mAh**
  - `mt6885_battery_table_cezanne.dtsi`、`mt6873_battery_table_{bomb,atom}.dtsi`、`mt6853_battery_table_cannon.dtsi`：曲线容量轴按 ×10/3 缩放。
  - 各平台 `mtk_battery_table.h` 的 `g_Q_MAX` / `g_Q_MAX_H_CURRENT` 同步更新。
  - `CHARGE_FULL` / `CHARGE_FULL_DESIGN` 上报 15000mAh，`CHARGE_COUNTER` 按 `level% × 15,000,000` 计算。
  - 增加运行时兜底：如果启动时 dtbo 还是原厂 4500mAh 曲线，内核会在启动早期把 profile 容量轴换算到 15000mAh；已换算过的曲线不重复处理。
  - 电池恢复路径的 qmax 合理性上限从 50000 提高到 500000（配合大容量缩放）。
- **LXC / Docker**
  - `cezanne`、`bomb`、`atom` 的 defconfig 打开 namespaces、cgroup（pids/device/cpu/net prio/net classid/blkio）、nftables、veth/bridge/macvlan/ipvlan/vxlan、ipvs 等容器所需选项。
  - `netprio_cgroup`：使用 `css->id` 作为 netprio 索引。

> `cezanne_user_defconfig` 同时打开 `CONFIG_BUILD_ARM64_DTB_OVERLAY_IMAGE`，`cezanne.dtbo` 会随内核构建生成。

## 产物清单

| 文件 | 说明 |
|---|---|
| `boot-cezanne.img.gz` | 新内核 + 原机 ramdisk/dtb 的 boot 镜像（gzip；解压后 64MiB），解压后 MD5 `0c9c6912966066b18e26096af5c665a9` |
| `boot-cezanne-backup-oldkernel.img.gz` | 刷机前原 boot 分区完整备份（gzip；解压后 64MiB），解压后 MD5 `a503f38fdd3aaf4e1e8ad5bbd74b0916` |
| `Image.gz-dtb-cezanne/bomb/atom` | 纯内核产物，供重打包/CI 用，**不能**直接 `fastboot flash` |
| `repack_boot.py` | 用 boot 备份 + 新内核重打包 boot.img 的脚本 |
| `刷机说明.md` | 最初的 boot/内核刷机说明（其中“dtbo 保持原厂”的说法已被本 README 的 dtbo 方案取代） |
| `dtbo/dtbo_backup_20261214-230633.full.img` | dtbo 分区完整 32MB 原厂备份，MD5 `efcc1a644ade87cad552cbdb8fe3ecec` |
| `dtbo/dtbo_modified_signed_legacy.img` | **当前设备使用的** dtbo：15000mAh 曲线 + 伪造 cert2 哈希（legacy / bypass_mode=1），MD5 `dd579b27b3364c5a0cbf5fed9ffa24a1` |
| `dtbo/dtbo_modified_signed_new.img` | 同一内容的 non-legacy（bypass_mode=0）变体，供较新的 V6 设备尝试，**本机未验证** |
| `dtbo/dtbo_modified_clean.img` / `dtbo_stock_clean.img` | 去掉证书的纯 dtbo 数据（92KB），仅用于分析，**不可直接刷** |
| `pwnage24mtk/` | 证书哈希覆盖脚本，来自 [kasnria001/pwnage24mtk](https://github.com/kasnria001/pwnage24mtk)；`sign_dtbo_cert.py` 是针对 cezanne dtbo 布局的适配版 |

## 当前设备状态（已验证）

- boot：`boot-cezanne.img` 已刷入，内核 `4.14.336-Ultra+ #4 SMP PREEMPT Mon Dec 14 22:57:08 CST 2026`。
- dtbo：`dtbo_modified_signed_legacy.img` 已刷入，SBC 校验通过。
- 电池：`Maximum capacity = 15000000`、`Design capacity = 15000000`、`Charge counter = 15000000`（100% 时）。
- expdb 启动日志：
  ```
  [SBC] image dtbo auth init pass
  [SBC] image dtbo cert vfy pass(11 ms)
  [SBC] dtbo vfy pass(1 ms)
  ```

## 刷入

```bash
# 0) 仓库中的 boot 镜像以 .gz 存放，刷机前先解压
gunzip -k k30u/boot-cezanne.img.gz
gunzip -k k30u/boot-cezanne-backup-oldkernel.img.gz

# 1) boot（可选，若当前已经是 boot-cezanne.img）
fastboot flash boot k30u/boot-cezanne.img

# 2) dtbo —— 必须刷完整 32MB 分区镜像
fastboot flash dtbo k30u/dtbo/dtbo_modified_signed_legacy.img

fastboot reboot
```

## dtbo 校验绕过说明

cezanne 的 dtbo 分区布局：

```
0x00000  dt_table_header (32B) + dt_table_entry (32B) + dtb
0x169a0  cert1 part_hdr_t + cert1 DER
0x17250  cert2 part_hdr_t + cert2 DER
0x18000  AVB0 vbmeta（未签名，仅 hash 描述符）
0x1ffffc0 AVB footer
```

SBC 校验（`sbc_en=1`）实际检查的哈希对象：

- header hash = `sha256(dtbo[0:32])`
- image hash = `sha256(dtbo[32:0x169a0])`（92544 字节）

`sign_dtbo_cert.py` 会：

1. 用新的 dtb 替换原 dtb（dtb 大小保持不变）；
2. 计算上述两个哈希；
3. 在 cert2 DER 前插入 `0xA0` 哈希覆盖块（OID `2.16.886.2454.2.4` / `2.16.886.2454.2.1`），legacy 模式再包一层原 DER 的 BIT STRING（bypass_mode=1）；
4. 更新 cert2 头的 `dsize`，保持 32MB 分区长度不变。

本机 AVB 未强制（`[avb] img_auth_required=0`、`avb_ret=0`、vbmeta flags=3、bootloader unlocked），所以只需让 SBC 通过。**不要**在未恢复原厂 dtbo 前锁回 bootloader 或开启 AVB 强制校验。

## 回刷原厂 dtbo

```bash
fastboot flash dtbo k30u/dtbo/dtbo_backup_20261214-230633.full.img
```

## 注意

- dtbo 分区校验覆盖到数据之后（含证书区），**不能只刷 92573 字节的 dtbo 数据**；只刷前面部分会因尾部旧字节导致 SBC 哈希不匹配而回退 recovery。
- `boot-cezanne.img` 未注入 KernelSU / Re:Kernel；原机内核带 `CONFIG_KSU=y`。需要 root 的话按仓库 CI 的 `USE_KERNELSU=true` 流程重新注入。
- bomb/atom 需用各自 ROM 的 boot 备份按 `repack_boot.py` 重新打包后再刷。
- `pwnage24mtk` 脚本仅用于安全研究/自有设备；请遵守其原始项目许可与免责声明。
