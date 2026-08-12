from django import forms
from .models import Report
from entities.models import Entity

class EntityChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.name

class ReportForm(forms.ModelForm):
    class Meta:
        model = Report
        fields = [
            "nama_laporan", "entity", "regulator", "portal_sistem",
            "frekuensi", "deadline_next", "pengunggah_freeform", "pic_name_freeform", "keterangan", "risk_level",
        ]
        widgets = {
            "deadline_next": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "keterangan": forms.Textarea(attrs={"rows": 2}),
            "pengunggah_freeform": forms.TextInput(attrs={"placeholder": "e.g. Budi, Siska"}),
            "pic_name_freeform": forms.TextInput(attrs={"placeholder": "e.g. Thoni, Danan, Jo"}),
            "portal_sistem": forms.TextInput(attrs={"placeholder": "e.g. SIGAP, APOLO, GoAML"}),
            "regulator": forms.TextInput(attrs={"placeholder": "e.g. OJK, Internal, BI, dst"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["entity"] = EntityChoiceField(
            queryset=Entity.objects.filter(is_active=True),
            required=False,
            label="Divisi",
            empty_label="----------",
        )
        self.fields["nama_laporan"].label = "Nama Pekerjaan"
        self.fields["regulator"].label = "Regulator"
        self.fields["regulator"].required = False
        self.fields["portal_sistem"].label = "Portal / Sistem"
        self.fields["frekuensi"].label = "Frekuensi"
        self.fields["frekuensi"].required = False
        self.fields["deadline_next"].label = "Deadline"
        self.fields["pengunggah_freeform"].label = "Pengunggah"
        self.fields["pic_name_freeform"].label = "PIC"
        self.fields["keterangan"].label = "Keterangan / Notes"
        for name, field in self.fields.items():
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = (existing + " form-input").strip()
