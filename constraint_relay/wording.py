"""Small distinctions shared by classification and budget ordering."""
import re


# "能不能加一列" asks a question. "性能不能下降" sets a constraint.
# Require a clause boundary, and leave an actual negation after it alone.
_ASK = re.compile(
    r"(?:^|[\s,，。！？?!：:；;])(?:请问|麻烦)?(?:[你我咱]们?)?"
    r"(?:能不能|要不要|可不可以)(?![不没别勿])")


def limit_text(text):
    """Mask only the question opener for limit detection, never for quoting."""
    if "不" not in text:
        return text
    return _ASK.sub(" ", text)
