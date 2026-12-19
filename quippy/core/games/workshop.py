"""Small shared runtime for preview games mixing writing and server-owned choices."""
from collections import Counter
from .preview import PreviewGame
from ..modes_action import card, option, meter
from ..types import CommandResult, Phase


def options(values, group=""):
    return [{**option(str(i),v), "group":group} for i,v in enumerate(values)]


class Workshop(PreviewGame):
    competitive=True
    total_rounds_default=3
    action_ms=25000
    max_players=12
    duration="5–10 min"

    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self.no_points=not self.competitive

    def setup(self):
        self.rows=[]
        self.stage_title=self.display_name
        self.prompt_text=self.instructions

    def text_task(self,pid):
        return None

    def eligible(self,pid):
        return pid in self.round_players

    def available(self,pid):
        return []

    def choices(self,pid):
        if pid in self.submissions or not self.eligible(pid) or self.text_task(pid) is not None:return []
        return self.available(pid)

    def waiting_for(self,pid):
        return self.eligible(pid)

    def finished(self):
        return all(p.id in self.submissions for p in self._writers() if self.waiting_for(p.id))

    def validate_input(self,pid,payload):
        if pid not in self.round_players or not self.players[pid].connected or not self.eligible(pid):
            return CommandResult(False,"Not your turn.","NOT_ELIGIBLE")
        if self.phase!=Phase.ANSWERING or self.paused or self.clock.now_ms()>=self.phase_end_ms:
            return CommandResult(False,"This task is over.","INVALID_PHASE")
        if payload.get("serial")!=self.phase_serial:
            return CommandResult(False,"This stage has changed.","STALE_PHASE")
        if pid in self.submissions:
            return CommandResult(False,"Already submitted.","DUPLICATE_SUBMISSION")
        return None

    def handle_player_command(self,pid,cmd_type,payload):
        if cmd_type=="answer":
            err=self.validate_input(pid,payload)
            if err is not None:return err
            if self.text_task(pid) is None:return CommandResult(False,"Use the game controls.","INVALID_PHASE")
            raw=payload.get("text")
            if not isinstance(raw,str) or not raw.strip():return CommandResult(False,"Write something first.","EMPTY_ANSWER")
            self.submissions[pid]=" ".join(raw.split())[:200]
            self.revisions[pid]+=1
            self._bump()
            return CommandResult(True)
        return super().handle_player_command(pid,cmd_type,payload)

    def _answer_prompt(self,pid):
        return self.text_task(pid) or self.prompt_text if self.phase==Phase.ANSWERING and pid in self.round_players else self.prompt_text

    def project_for_player(self,pid):
        out=super().project_for_player(pid)
        if self.phase==Phase.ANSWERING and pid in self.round_players and self.eligible(pid) and pid not in self.submissions:
            task=self.text_task(pid)
            if task is not None:
                out.update(screen="answer",prompt=task,maxAnswerLength=200,writingRole=self.stage_title)
                out.pop("action",None)
        return out

    def project_for_presentation(self):
        out=super().project_for_presentation()
        if self.phase==Phase.ANSWERING:
            eligible=[p.id for p in self._writers() if self.waiting_for(p.id)]
            out["actionBoard"]["progress"]=f"{sum(p in self.submissions for p in eligible)}/{len(eligible)} ready"
        return out

    def private(self,pid):
        return self.public()

    def public(self):
        return dict(title=self.stage_title,description=self.prompt_text,cards=list(self.rows))

    def award(self,pid,amount):
        if pid in self.players:self.players[pid].score+=amount

    def name(self,pid):
        return self.players[pid].name if pid in self.players else "The room"

    def completed(self,title,note=""):
        self._finish(title,note or title)

    def picked(self,pid,values,default=0):
        value=self.submissions.get(pid,str(default))
        return values[int(value)] if value.isdigit() and int(value)<len(values) else values[default]
