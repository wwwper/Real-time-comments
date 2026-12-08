# 情绪模型

- 原始模型为 [lxyuan/distilbert-base-multilingual-cased-sentiments-student](https://huggingface.co/lxyuan/distilbert-base-multilingual-cased-sentiments-student/tree/cf991100d706c13c0a080c097134c05b7f436c45)，上游标注 Apache 2.0 许可。
- 本项目采用 [Xenova 转换的 ONNX 量化权重](https://huggingface.co/Xenova/distilbert-base-multilingual-cased-sentiments-student/tree/9d9ac661fd7b0b48535a1fc99b20ae6947629e65)及同修订的 tokenizer、配置文件。校验值及下载路径固定在 [fetch_model.py](../../scripts/fetch_model.py)。保留 [Apache 2.0 许可证](LICENSE-APACHE.txt)。
- 标签映射为 `0: positive`、`1: neutral`、`2: negative`。权重由构建或本地准备步骤下载并校验，应用进程只读取本地权重。中文办公校准策略将模型正面分数在 0.65 至 0.80 之间且缺乏正向词证据的文本归为中性。其他预测沿用 0.65 最低分与 0.15 最低领先阈值。样例见 [test_sentiment.py](../../tests/test_sentiment.py)。
- 演示账号使用的两张头像来自项目随附的 Figma 原型。
