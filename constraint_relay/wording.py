"""Small distinctions shared by classification and budget ordering."""
import re


# Keep “分别改”, “类别设置” and “特别注意” out of the negative grammar.
# An object may itself end with 区 or 分, as in “工作区别动”.
# Test the literal before the lookbehinds. Most turns don't contain it.
AVOID = r"别(?:(?<![分区类特性识级个单辨鉴甄差告离诀判]别)|(?<=[作存冲分选时]区别)|(?<=部分别))"
COLLOQUIAL_LIMIT = (
    r"(?:也|先|都|就|可|千万|暂时|务必|记得|请)别(?!人|的|名|处|家|样|忘)[\u3400-\u9fff]|"
    + AVOID + r"(?:顺手|擅自|直接|自动|随便|影响|重[建算置排写启]|引入|访问|"
              r"执行|运行|触发|替换|清空|连接|[把再给带用让去将设靠填发写跑做开放建读进传漏加扣拆占挪换变拉])")


# "能不能加一列" asks a question. "性能不能下降" sets a constraint.
# Require a clause boundary, and leave an actual negation after it alone.
_ASK = re.compile(
    r"(?:^|[\s,，。！？?!：:；;])(?:请问|麻烦)?(?:[你我咱它他她]们?)?"
    r"(?:能不能|要不要|可不可以)(?![不没别勿])")


def limit_text(text):
    """Mask only the question opener for limit detection, never for quoting."""
    if "不" not in text:
        return text
    return _ASK.sub(" ", text)
