# 数据、字段和可见时间

主实验使用 Alibaba PAI GPU v2020。发布方记录的是 2020 年 7–8 月的混合训练与推理负载，时间戳减去了脱敏常量。文中的“第 28 天”是时间戳除以 86,400 后的相对日编号。原始 CSV 无表头，列的顺序按照固定版本的字段字典解析。[发布方字段字典](https://github.com/alibaba/clusterdata/blob/3858992ca41bf92082e6d6522ddf0bebd14e838b/cluster-trace-gpu-v2020/README.md)

| 表 | 参与的字段 | 用途及可见时间 |
|---|---|---|
| job | job_name、user、start_time | 连接键、租户及作业提交时刻。调度器从提交时刻起可见。 |
| job | status、end_time | 离线选取成功队列并检查时序。进入拟合或余量校准的记录，还独立核对作业层终态在相应训练截止点前已经产生。 |
| task | job_name、inst_num、plan_gpu | 固定宽度为实例数乘以每实例计划卡数。plan_gpu 以 100 为一张卡。原始提交清单缺失，回放把该宽度作为声明值。 |
| task | status、start_time、end_time | 成功且时序有效的单任务，其参考服务为结束减启动。只有仿真环境、离线评估及明确标出的真值对照可以读取服务真值。 |
| task | gpu_type | 字段记录历史实际分配的卡型，主实验不将它当成提交者需求。 |
| 合成 | class、domain、speed、checkpoint | 对租户哈希得到偏好设备类型。主设置为四个八卡域。在偏好和非偏好域每秒推进 4 和 3 个参考单位，读、写各占卡 30 秒。 |

## 获取与校验

在项目根目录执行 `python scripts/prepare.py`。脚本由发布方 OSS 下载 job、task 两个压缩包，解包后按原始字节验证 SHA-256。首选下载点和作者提供的镜像均可追溯。下载压缩包合计 97,579,549 字节。[发布方下载脚本](https://github.com/alibaba/clusterdata/blob/3858992ca41bf92082e6d6522ddf0bebd14e838b/cluster-trace-gpu-v2020/data/download_data.sh) [作者镜像](https://github.com/qzweng/clusterdata-cluster-trace-gpu-v2020-data/tree/e60d925fec479a526f4fb99379dfadefeab30c8e)

| 原始文件 | 行数 | SHA-256 |
|---|---:|---|
| pai_job_table.csv | 1,055,501 | 379ecb3becaba347f44a53bf7eb53e54b185221b2a0338a3f828828d269ba96c |
| pai_task_table.csv | 1,261,050 | 6954802b457305f8a9e480ef97c40060baee59649fd3adc62c5a1e048aa058de |

单任务是按所有任务行判断的，因此同时含 CPU 参数服务器与 GPU worker 的作业也会筛除。处理时拒绝重复或缺失连接、非成功状态、非法字段或时序、分数卡、零卡、宽度大于八及日历范围外的记录。互斥筛除计数、各分段文件 SHA-256 和完整保留数见 [数据清单](data/derived/manifest.json)。每个成功样本都是已知有时长标签的历史作业，这一选择限制了结果对失败作业和真实积压队列的外推。

| 相对日（左闭右开） | 用途 | 入选 | 宽作业 | 进入估计的已结束样本 |
|---|---|---:|---:|---:|
| 0–14 | 历史中位数，保留全部合格历史 | 5,530 | 242 | 5,344 |
| 14–21 | 独立余量校准 | 1,943 | 75 | 1,927 |
| 21–28 | 容量小试及选择对手 | 1,938 | 82 | — |
| 28–56 | 冻结后测试 | 8,057 | 353 | — |

第 14 天起，对 UTF-8 作业名计算 SHA-256，将前四个字节按大端无符号数解释，模 16 等于零时保留。同一作业进入各策略和各容量点的规则相同。每日独立从空队列开始，24 小时后排空。训练、校准数据标签上界及跨组 ID 互斥见 [数据审计程序](scripts/check_data.py)。

## 外部复现与许可

灵骏 2023 仅用于重跑 Malabanan 发布的原始对照。脚本从固定提交取得 job、worker、topo 三表，使用作者发布的预测文件。输入哈希与依赖版本见 [外部复现记录](results/prior-reproduction.json)。灵骏数据仓库列有 Apache-2.0，作者模拟器仓库列有 MIT。[灵骏数据](https://github.com/alibaba/alibaba-lingjun-dataset-2023/tree/2ad3fd1e2fd16222cc018827fb84f3a3ff220bb9) [模拟器](https://github.com/Midashie/backfilling-not-prediction/tree/70b28a5dde7c136599d00b1565e5bde72bf5a878)

PAI v2020 仓库鼓励学习和研究使用，本次核对未发现覆盖数据再分发的独立许可证。原始数据、派生逐作业输入和含匿名标识的逐作业日志仅保存在本地，默认 Git 忽略，公开者可从源站重新生成。原创新代码与证明使用项目 [MIT 许可证](LICENSE)。预测器是历史统计量，无外部模型权重。IEEEtran、依赖包和系统字体适用各自原许可。[PAI 项目说明](https://github.com/alibaba/clusterdata/tree/3858992ca41bf92082e6d6522ddf0bebd14e838b)
