"""
Show every account and whether ACE BOT can size for it.

    python manage.py check_profiles

When the assistant says "you haven't saved your measurements yet" but you
believe you have, this shows which account actually holds them. The usual
cause is being signed in as a different account from the one the
measurements were saved on.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from store.models import UserProfile

User = get_user_model()


class Command(BaseCommand):
    help = "List accounts and their saved measurements."

    def handle(self, *args, **options):
        out = self.stdout
        users = User.objects.all().order_by("id")

        if not users:
            out.write(self.style.ERROR("\n  No accounts exist.\n"))
            return

        out.write("")
        out.write(f"  {'id':>3}  {'username':28} {'email':26} "
                  f"{'chest':>6}{'waist':>6}{'hip':>5}{'shoe':>6}  sizing")
        out.write("  " + "-" * 92)

        for u in users:
            profile = UserProfile.objects.filter(user=u).first()

            if profile is None:
                state = self.style.WARNING("NO PROFILE ROW")
                chest = waist = hip = shoe = "-"
            else:
                chest = profile.chest_cm or "-"
                waist = profile.waist_cm or "-"
                hip = profile.hip_cm or "-"
                shoe = f"{profile.shoe_size_uk:g}" if profile.shoe_size_uk else "-"
                if profile.has_measurements:
                    state = self.style.SUCCESS("apparel OK")
                    if profile.shoe_size_uk:
                        state = self.style.SUCCESS("apparel + shoes OK")
                elif profile.shoe_size_uk:
                    state = self.style.WARNING("shoes only")
                else:
                    state = self.style.ERROR("nothing saved")

            flags = []
            if u.is_superuser:
                flags.append("admin")
            if not u.is_active:
                flags.append("inactive")
            suffix = f"  [{', '.join(flags)}]" if flags else ""

            out.write(
                f"  {u.id:>3}  {u.username[:28]:28} {(u.email or '-')[:26]:26} "
                f"{str(chest):>6}{str(waist):>6}{str(hip):>5}{str(shoe):>6}  "
                f"{state}{suffix}"
            )

        out.write("")
        ready = sum(
            1 for u in users
            if (p := UserProfile.objects.filter(user=u).first())
            and p.has_measurements
        )
        out.write(f"  {ready} of {users.count()} accounts can get an apparel "
                  f"size recommendation.")
        out.write("")
        out.write("  If the account you are signed in as shows 'nothing saved',")
        out.write("  that is the answer: the measurements are on another account.")
        out.write("  Check the top-right profile icon to see who you are.")
        out.write("")
