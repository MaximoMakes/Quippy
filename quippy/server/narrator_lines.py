"""Server prewarm bank, mirrored from web/shared/audio.js."""

NARRATOR_LINES = {
    "custom": {
        "lobby": "Welcome to Quippy! Grab your phones, scan the code on the screen, and get ready to prove you're actually funny.",
        "intro": "New round starting now!",
        "answering": "Time is ticking down—lock in your best answer before it's too late!",
        "voting": "Time to vote!",
        "reveal": "Ooh, that was a rough matchup...",
        "landslide": "Unbelievable! That's a total landslide victory!",
        "final": "Final round—The Last Lash!",
        "winner": "Give it up for tonight's undisputed Quippy champion!"
    },
    "gamer": {
        "lobby": "Welcome, everybody! Tonight's challenge is to make the most ridiculous joke imaginable.",
        "intro": "Okay. Here we go. This is going to get interesting.",
        "answering": "Think carefully. Or don't. The chaos is entirely up to you.",
        "voting": "Oh boy. Let's see what you came up with.",
        "reveal": "And the moment of truth is here.",
        "landslide": "What an absolutely ridiculous clean sweep!",
        "final": "One last challenge. Everything is on the line.",
        "winner": "Incredible. Give it up for our champion!"
    },
    "rfk": {
        "lobby": "Welcome to Quippy. Let's see what this room can come up with.",
        "intro": "A fresh challenge. Pay attention to the details.",
        "answering": "You have time to make a good decision. Or a very funny one.",
        "voting": "The decision is yours. Cast your vote.",
        "reveal": "Here is how the room decided.",
        "landslide": "Well, that is a remarkably decisive result.",
        "final": "One last challenge remains.",
        "winner": "Congratulations to our champion. And thank you for playing."
    },
    "quipity": {
        "lobby": "Oh, hello there! I'm Quipity. Come on in. We're going to have such a wonderfully silly time!",
        "intro": "Ready for a little mischief? Here comes the next round!",
        "answering": "Think of something funny! Something a little unexpected. Go on!",
        "voting": "Ooh! Which one tickles your funny bone? You decide!",
        "reveal": "And the winner is... oh, how delightful!",
        "landslide": "Oh my! A clean sweep. You absolute menace!",
        "final": "One more little challenge. Make me laugh!",
        "winner": "Ta-da! Our champion of chaos. Aren't you clever!"
    },
    "sidekick": {
        "lobby": "Hey, everyone. I'm Sidekick. My job is to read the jokes. Yours is to make me regret taking this job.",
        "intro": "New round. New opportunities to make questionable choices. Let's get into it.",
        "answering": "Think of something funny. Overthinking it is technically my department.",
        "voting": "Two answers. One decision. This is where the scientific method breaks down.",
        "reveal": "Well, the results are in. That was certainly a decision.",
        "landslide": "Unanimous. Apparently we have discovered the optimal joke.",
        "final": "One last prompt. Big fella, this is your moment.",
        "winner": "Congratulations! You have officially outperformed everyone at being ridiculous."
    }
}

CUE_ORDER = ("lobby", "intro", "answering", "voting", "reveal", "landslide", "final", "winner")

REACTIONS = (
    "Well, that split the room right down the middle.",
    "Three in a row! Somebody is on a roll.",
    "A comeback! The scoreboard just got interesting.",
    "I think we may have underestimated this room.",
    "Order in the court. That evidence was certainly something.",
    "The courtroom will never financially recover from this.",
    "I am legally obligated to say that was not a real investment.",
    "Reality remains considerably stranger than fiction.",
    "I expect the museum to call any minute now.",
    "That is a wrap. Please do not ask about the budget.",
)
