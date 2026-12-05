from django.contrib import admin

from workflow import models as m

for model in (m.StageAssignment, m.ReviewRound, m.ReviewAssignment, m.ReviewComment, m.EditorDecision, m.Query, m.QueryNote, m.EventLog, m.Notification):
    admin.site.register(model)
