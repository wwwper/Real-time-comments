import json

from app.sentiment.rules import choose_label

MODEL_VERSION = "xenova-9d9ac661-q8-office-v1"


class LocalModel:
    def __init__(self, folder):
        import numpy
        from onnxruntime import InferenceSession, SessionOptions
        from tokenizers import Tokenizer

        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.labels = config["id2label"]
        if list(self.labels.values()) != ["positive", "neutral", "negative"]:
            raise ValueError("Unexpected label mapping")
        self.np = numpy
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=config["max_position_embeddings"])
        options = SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.model = InferenceSession(
            str(folder / "model_quantized.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_names = {item.name for item in self.model.get_inputs()}

    def scores(self, text):
        encoded = self.tokenizer.encode(text)
        inputs = {
            "input_ids": encoded.ids,
            "attention_mask": encoded.attention_mask,
            "token_type_ids": encoded.type_ids,
        }
        logits = self.model.run(
            None, {name: self.np.array([inputs[name]], dtype=self.np.int64) for name in self.input_names}
        )[0][0]
        weights = self.np.exp(logits - logits.max())
        return {self.labels[str(index)]: float(value) for index, value in enumerate(weights / weights.sum())}

    def classify(self, text):
        return choose_label(text, self.scores(text))


def worker(connection, folder):
    with connection:
        try:
            model = LocalModel(folder)
            model.scores("本地模型预热。")
            connection.send(("ready", None))
            while True:
                job_id, text = connection.recv()
                connection.send((job_id, model.classify(text)))
        except (EOFError, BrokenPipeError):
            return
        except Exception as error:  # noqa: BLE001 - report unexpected failures to the supervising process
            connection.send(("error", type(error).__name__))
