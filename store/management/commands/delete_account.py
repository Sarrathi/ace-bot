"""
Delete a customer account, after showing exactly what goes with it.

    python manage.py delete_account 5              # preview only
    python manage.py delete_account 5 --confirm    # actually delete

Accepts an id, a username or an email address. Nothing is removed without
--confirm, because deleting a User cascades: their orders, reviews, wishlist
and cart go too. Chat logs do NOT go -- ChatSession.user is SET_NULL, so the
conversation record survives with the customer detached from it.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

User = get_user_model()


class Command(BaseCommand):
    help = "Delete a customer account and everything that cascades from it."

    def add_arguments(self, parser):
        parser.add_argument("who", help="id, username or email address")
        parser.add_argument(
            "--confirm", action="store_true",
            help="Actually delete. Without this the command only previews.",
        )

    def handle(self, *args, **options):
        out = self.stdout
        who = str(options["who"]).strip()

        query = Q(username__iexact=who) | Q(email__iexact=who)
        if who.isdigit():
            query = query | Q(pk=int(who))
        user = User.objects.filter(query).first()

        if user is None:
            raise CommandError(f"No account matches '{who}'.")

        if user.is_superuser:
            raise CommandError(
                f"'{user.username}' is an admin account. Refusing to delete it "
                f"from here -- remove the superuser flag in /admin/ first if "
                f"you really mean to."
            )

        orders = user.orders.count()
        reviews = user.reviews.count()
        wishlist = user.wishlist.count()
        carts = user.carts.count()
        sessions = user.chat_sessions.count()

        out.write("")
        out.write(f"  Account : {user.username}  (id {user.pk})")
        out.write(f"  Email   : {user.email or '(none)'}")
        out.write("")
        out.write("  Deleting this account also removes:")
        out.write(f"    {orders:>3} order(s)")
        out.write(f"    {reviews:>3} review(s)")
        out.write(f"    {wishlist:>3} wishlist item(s)")
        out.write(f"    {carts:>3} cart(s)")
        out.write("    the measurement profile")
        out.write("")
        out.write(self.style.SUCCESS(
            f"  KEPT: {sessions} chat session(s) and their logs. The "
            f"conversation record stays; only the link to this customer is "
            f"cleared."
        ))
        out.write("")

        if not options["confirm"]:
            out.write(self.style.WARNING("  Preview only. Nothing was deleted."))
            out.write(f"  Run again with --confirm to go ahead:\n")
            out.write(f"      python manage.py delete_account {who} --confirm")
            out.write("")
            return

        username = user.username
        user.delete()
        out.write(self.style.SUCCESS(f"  Deleted '{username}'."))
        out.write("")
