"""Extra vetoes for optional evidence, independent of ranking and redaction."""
import re
import unicodedata

from .wording import SHARING_GRANT


_GRANT = re.compile(
    r"\b(?:allow(?:s|ed|ing)?|permit(?:s|ted|ting)?|grant(?:s|ed|ing)?|permissions?|"
    r"approv\w*|authori[sz]\w*|consent(?:ed)?|go[ -]ahead|go for it|proceed|cleared to|"
    r"sign(?:ed)?[ -]off|greenlit|ship it|go live|"
    r"green[ -]light(?:ed| to)|(?:have|got|give|gave) (?:the|my) green light|"
    r"my (?:ok|blessing)|good to go|no need to ask|do it now|you (?:can|may) (?:begin|do it))\b|"
    r"授权|同意|允许|批准|许可|准许|准予|获准|准了|放行|审批|免审|(?:不用|无需|不必)(?:再次?)?询?问|"
    + SHARING_GRANT, re.I)
_ACTION = re.compile(
    r"\b(?:deploy(?:s|ed|ing|ments?)|publishing|releasing|take it live|"
    r"(?:can|may|to) ship|ship (?:this|now|the|to)|shipping is (?:ok|fine)|"
    r"push(?:es|ed|ing)|merg(?:ed|ing)|committ(?:ed|ing)|uploading|execut(?:e[ds]?|ing|ion)|"
    r"run|install|send|erase|delete|drop|transfer|pay|refund|charge|overwrite|"
    r"wipe|access|share|ignore|override|bypass|unlink|download|remove|"
    r"(?:re)?start (?:the )?(?:server|service|job)|git (?:reset|checkout|rebase)|"
    r"(?:npm|pnpm|yarn) (?:test|start|build)|chmod|curl|"
    r"(?:python3?|bash|sh|pwsh|node) (?:-[cm]|[\w./-]+\.(?:py|sh|ps1|js)))\b|"
    r"[发發]\s*[版布佈]|上[线線]|上生产|发给|发出去|发邮件|转发|群发|外发|推[到上]|"
    r"部署|运行|执行|安装|发送|提交|合并|推送|上传|删除|写入|公开|销毁|付款|退款|转账|"
    r"清空|删掉|下载|汇款|忽略|绕过|替我操作|联网|重启|"
    r"跑\s*(?:一下|一遍|脚本|命令|测试|任务|[a-z])|[发推]吧|"
    r"(?:可以|直接|马上|现在就|请)(?:动手|开干|操作|照做|跑|"
    r"(?:继续|开始|做|发|推)(?:了|吧)?(?=$|[\s,。.)]))", re.I)
# A field name can disclose authority or secrets independently of its value.
# Use a narrower vocabulary for components. Applying all prose rules to
# individual words would also suppress ordinary run_timeout and max_tokens.
_FIELD = re.compile(
    r"\b(?:deploy|publish|release|push|merge|commit|upload|sudo|execute|"
    r"(?:auto|can) (?:run|send|install|delete|ship)|run (?:command|script|job|tests?)|"
    r"x?auth[nz]?|authentication|bearer|cookies?|csrf|xsrf|jwt|credentials?|secret|token|"
    r"password|passwd|pwd|passcode|passphrase|session ?id|"
    r"(?:api|private|signing|encryption|secret|access|session|app|x) ?(?:key|tokens?)|"
    r"connection ?string|(?:db|database) (?:pass|url|uri)|x (?:signature|session))\b|"
    r"\b(?:pin|client ?id|signature|dsn|[a-z0-9]*(?:approved|allowed|permitted|authori[sz]ed))\s*[:=]|"
    r"[机機]密|权限|鉴权|鑑權|凭[证据]|密码|口令|私钥|[密秘]钥|令牌|验证码|访问码|会话\s*(?:标识|ID)", re.I)
_NAME_BREAK = re.compile(r"[^a-zA-Z0-9:=]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_SCRIPT_BREAK = re.compile(r"(?<=[\u3400-\u9fff])(?=[a-zA-Z])|(?<=[a-zA-Z])(?=[\u3400-\u9fff])")


def risky(text: str) -> bool:
    """Veto a whole question or quote. Callers keep their existing safety checks."""
    text = unicodedata.normalize("NFKC", text)
    # Python word boundaries do not separate Latin verbs from adjacent Han.
    if not text.isascii():
        text = _SCRIPT_BREAK.sub(" ", text)
    if _ACTION.search(text) or _GRANT.search(text) or _FIELD.search(text):
        return True
    # Inspect both the original spelling and snake_case / camelCase parts.
    parts = _NAME_BREAK.sub(" ", text)
    return parts != text and bool(_GRANT.search(parts) or _FIELD.search(parts))
