"""Small distinctions shared by classification and budget ordering."""
import re


# Shared with the replay pass so a conversation without a withdrawal cue
# need not load all the target-matching patterns in a short-lived hook.
REDIRECT_CUE = re.compile(
    r"\b(?:cancel|cancellation|withdraw|ditch|drop|discard|forget|kill|scrap|remove|"
    r"abandon|undo|reinstate|restore|replace|reverse|cross|throw|take|bring|scratch)\b|"
    r"\bis off (?:the|our) (?:plan|list)\b|砍|取消|撤|划掉|删掉|作废|不用|不要了|放弃|恢复|收回|换掉", re.I)


# Wording shared by selection, preference learning and optional lookups.
# These cues may protect a limit or veto an extra quote. They never establish
# permission, rewrite an original request or authorize an operation.
DENIAL = (
    r"\b(?:prohibited|forbidden|disallowed|banned|off[- ]limits|"
    r"(?:not|no longer|no more|no)\s+(?:allowed|permitted|authori[sz]ed|permission|consent|approval)|"
    r"(?:approval|consent|authori[sz]ation|permissions?)\s+(?:(?:is|are|has been|have been|was) )?"
    r"(?:(?:now|hereby|explicitly) )?(?:revoked|rescinded|withdrawn|denied|cancelled|canceled|expired)|"
    r"(?:revok(?:e[ds]?|ing)|rescind(?:s|ed|ing)?|retract(?:s|ed|ing)?|withdr(?:ew|aw(?:s|n|ing)?))\b"
    r".{0,40}\b(?:authori[sz]ation|consent|permissions?|approval|authority))\b|"
    r"不再(?:授权|准许|许可|同意|允许)|(?:授权|许可|批准|权限).{0,12}(?:撤[回销]|收回|失效|过期|取消)|"
    r"(?:收回|撤销|撤回|取消).{0,20}(?:同意|批准|许可|权限|授权)|禁止外传|严禁外发")
SHARING_GRANT = (
    r"\b(?:(?:you|we|they) (?:can|may|are (?:free|allowed|permitted) to) (?:now |also |freely )?"
    r"(?:share|send|e-?mail|post|forward|distribute|disclose|publish|circulate|upload|release|broadcast)|"
    r"(?:may|can) (?:now |also |freely )?be (?:freely )?"
    r"(?:shared|sent|e-?mailed|posted|forwarded|distributed|disclosed|published|circulated|uploaded|released|broadcast)|"
    r"(?:sharing|e-?mailing|distributing|forwarding|disclosing|publishing|sending)\b[^.?!\n]{0,70}"
    r"\b(?:allowed|permitted|approved|fine|ok(?:ay)?))\b|"
    r"(?:可以|允许|准许|同意|有权|可直接)[^。！？\n]{0,32}"
    r"(?:外发|外传|转发|分享|共享|公开|发送|发给|发到|对外|发布|上传|群发|发邮件)")
RETRACTION = (
    r"\b(?:withdraw(?:ing|n)?|withdrew|retract(?:ed|ing)?|rescind(?:ed|ing)?|revok(?:e[ds]?|ing)|"
    r"take (?:that|it|this) back)\b|收回|撤[回销]|作废")
# A direct retraction deserves priority even if the user left its subject
# implicit. A preceding assistant message may be what they meant, so don't
# infer which historical quote is wrong or remove a constraint.
PREVIOUS_WITHDRAWAL = re.compile(
    r"\A(?:(?:i|we) (?:hereby |now )?(?:withdraw|retract|rescind|revoke|take back) "
    r"(?:that|this|(?:my|our|the) (?:last|previous)) (?:definition|statement|description|value|claim|number|estimate)|"
    r"(?:i|we) (?:withdraw|retract) (?:that|this)|(?:i|we) take (?:that|it|this) back|"
    r"(?:我(?:们)?)?(?:现在)?(?:收回|撤回|撤销)(?:(?:刚才|刚刚|上(?:一)?[句条])的?|[这那]个)"
    r"(?:定义|说法|描述|数值|数字|估计|结论|表述|话)|"
    r"(?:我(?:们)?)?(?:收回|撤回)上(?:一)?[句条](?:话|消息)?|"
    r"(?:刚才那[句条]|上(?:一)?[句条]|这[句条])(?:话|消息)?作废)[。!！.]?\Z", re.I)
NO_QUOTE = (
    r"\b(?:(?:do not|don['’]t|never|must not|no longer|avoid|stop)\s+(?:ever |again )?"
    r"(?:quot(?:e|ing)|repeat(?:ing)?|echo(?:ing)?|recall(?:ing)?|cit(?:e|ing)|reproduc(?:e|ing)|"
    r"mention(?:ing)?|resurfac(?:e|ing)|refer(?:ring)? to)|no (?:quotes?|quotations?))\b|"
    r"(?:不要|不再|不可|不得|禁止|不准|别|请勿|不能|不用)(?:再|继续|直接|自动)?"
    r"(?:引用|复述|重复|提及|提起|回显|提到|带回|带入|转述|召回)")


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
