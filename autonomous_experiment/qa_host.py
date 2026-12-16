"""Accelerated host used only by the browser QA script."""
import os
import sys
import threading
from engine import Experiment
from server import make_server


class QAExperiment(Experiment):
    def create(self, mode='human', rt_feedback=False, now=None, durations=None, **kwargs):
        return super().create(mode,rt_feedback,now,dict(decision=3,result=2,rest=1),**kwargs)


if __name__=='__main__':
    engine=QAExperiment(sys.argv[1])
    server=make_server(engine,os.environ['EXPERIMENT_ADMIN_PASSWORD'],port=0)
    def tick():
        while True:
            engine.tick()
            threading.Event().wait(.05)
    threading.Thread(target=tick,daemon=True).start()
    print(server.server_port,flush=True)
    server.serve_forever()
