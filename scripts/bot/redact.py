"""公開 repo 的輸出遮蔽：precheck 與 autofix 共用。"""
import re
from pathlib import Path

EMAIL = re.compile(r"[\w.+%-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")


def _replace_path(text: str, path: str, placeholder: str) -> str:
    # 正反斜線都算；OSError 的訊息是 repr 過的路徑，反斜線會成對出現
    pattern = r"[\\/]+".join(map(re.escape, re.split(r"[\\/]+", path)))
    return re.sub(pattern + r"(?![\w-])", placeholder, text, flags=re.IGNORECASE)


def _home(text: str) -> str:
    home = Path.home()
    # 家目錄是根目錄時不換，否則每個斜線都中
    return text if home.parent == home else _replace_path(text, str(home), "~")


def redact(text: str) -> str:
    """家目錄換成 ~，email 換成 <email>。"""
    return EMAIL.sub("<email>", _home(text))


def scrub(text: str, roots: set[str]) -> str:
    """repo 路徑換成 <repo>，再走 redact。redact 只認家目錄，repo 放在別處要靠這裡。
    已經遮過家目錄的文字（~ 開頭的 repo 路徑）也要換掉。"""
    spellings = {s for root in roots if Path(root).parent != Path(root) for s in (root, _home(root))}
    for spelling in sorted(spellings, key=len, reverse=True):
        text = _replace_path(text, spelling, "<repo>")
    return redact(text)


def repo_roots(repo: Path) -> set[str]:
    """本輪要遮的根目錄：repo（給定與解析後兩種寫法），linked worktree 再加主 checkout。"""
    roots = {str(repo.absolute()), str(repo.resolve())}
    dotgit = repo / ".git"
    try:
        if dotgit.is_file():  # gitdir: <主>/.git/worktrees/<名>
            gitdir = repo / dotgit.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
            common = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve()
            roots.add(str(common.parent if common.name == ".git" else common))
    except (OSError, ValueError):
        pass  # 讀不出主 checkout 時至少遮 repo 本身；這裡丟例外會讓未遮蔽的 traceback 先出去
    return roots
