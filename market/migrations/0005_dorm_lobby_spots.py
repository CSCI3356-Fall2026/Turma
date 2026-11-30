"""Dorm lobbies join the campus safe meetup spots (core.constants.DORM_LOBBIES)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("market", "0004_savedlisting"),
    ]

    operations = [
        migrations.AlterField(
            model_name="listing",
            name="meetup_spot",
            field=models.CharField(
                choices=[
                    ("O’Neill Library lobby", "O’Neill Library lobby"),
                    ("Walsh lobby", "Walsh lobby"),
                    (
                        "Lower lobby (Corcoran Commons)",
                        "Lower lobby (Corcoran Commons)",
                    ),
                    ("Mods gate", "Mods gate"),
                    ("Fulton Hall lobby", "Fulton Hall lobby"),
                    ("Stokes lobby", "Stokes lobby"),
                    (
                        "Newton Campus Trinity Chapel lot",
                        "Newton Campus Trinity Chapel lot",
                    ),
                    ("The Rat", "The Rat"),
                    ("2150 Commonwealth Ave lobby", "2150 Commonwealth Ave lobby"),
                    ("66 Commonwealth Ave lobby", "66 Commonwealth Ave lobby"),
                    ("90 St. Thomas More lobby", "90 St. Thomas More lobby"),
                    ("Cheverus Hall lobby", "Cheverus Hall lobby"),
                    ("Claver Hall lobby", "Claver Hall lobby"),
                    ("Cushing Hall lobby", "Cushing Hall lobby"),
                    ("Duchesne Hall lobby", "Duchesne Hall lobby"),
                    ("Edmonds Hall lobby", "Edmonds Hall lobby"),
                    ("Fenwick Hall lobby", "Fenwick Hall lobby"),
                    ("Fitzpatrick Hall lobby", "Fitzpatrick Hall lobby"),
                    ("Gabelli Hall lobby", "Gabelli Hall lobby"),
                    ("Gonzaga Hall lobby", "Gonzaga Hall lobby"),
                    ("Greycliff Hall lobby", "Greycliff Hall lobby"),
                    ("Hardey Hall lobby", "Hardey Hall lobby"),
                    ("Ignacio Hall lobby", "Ignacio Hall lobby"),
                    ("Keyes Hall lobby", "Keyes Hall lobby"),
                    ("Kostka Hall lobby", "Kostka Hall lobby"),
                    ("Loyola Hall lobby", "Loyola Hall lobby"),
                    ("Medeiros Hall lobby", "Medeiros Hall lobby"),
                    ("Roncalli Hall lobby", "Roncalli Hall lobby"),
                    ("Rubenstein Hall lobby", "Rubenstein Hall lobby"),
                    ("Shaw House lobby", "Shaw House lobby"),
                    ("Stayer Hall lobby", "Stayer Hall lobby"),
                    ("Vanderslice Hall lobby", "Vanderslice Hall lobby"),
                    ("Voute Hall lobby", "Voute Hall lobby"),
                    ("Welch Hall lobby", "Welch Hall lobby"),
                    ("Williams Hall lobby", "Williams Hall lobby"),
                    ("Xavier Hall lobby", "Xavier Hall lobby"),
                ],
                max_length=60,
            ),
        ),
    ]
