"""Default publishing destinations. Seeded once, then editable in the app.

Platform policies change. The guidance here is a starting point, so every entry
asks the publisher to check the platform's current rules.
"""

import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import PublishingPlatform

PLATFORMS: list[dict] = [
    dict(
        slug="own_website", name="My Own Website", url="", category="Owned site",
        content_format="original", min_words=600, max_words=3000, is_primary=True,
        structure="The complete original article with H2 and H3 sections, conclusion and FAQs.",
        audience="Your site visitors and searchers",
        link_guidance="Link to relevant pages on your site and cite external sources.",
        publishing_instructions=[
            "Create a new post in your CMS.",
            "Paste the HTML or Markdown version and set the slug, SEO title and meta description.",
            "Upload the approved featured image and set its alt text.",
            "Publish here first, then record the live URL so other platforms can reference it.",
        ],
        compliance_warnings=["Review the fact-check report before publishing."],
    ),
    dict(
        slug="blogger", name="Blogger", url="https://www.blogger.com/", category="Blogging",
        content_format="html_article", min_words=500, max_words=1200,
        structure="A full but rewritten article: short introduction, H2 sections, lists where useful, brief close.",
        audience="General readers arriving from search",
        link_guidance="One or two contextual links inside relevant paragraphs.",
        publishing_instructions=[
            "Create a new post and switch the editor to HTML view.",
            "Paste the HTML version, then return to Compose view to check it.",
            "Add the tags as Labels and the meta description as Search Description.",
        ],
        compliance_warnings=["Do not post near-duplicate articles across several blogs."],
    ),
    dict(
        slug="medium", name="Medium", url="https://medium.com/", category="Publishing network",
        content_format="article", min_words=600, max_words=1400,
        structure="A narrative article with a strong headline, subtitle, short paragraphs and H2 sections.",
        audience="Curious professionals who read for insight",
        link_guidance="Reference the original once in context. Avoid link lists.",
        publishing_instructions=[
            "Create a new story and paste the content.",
            "If this closely follows your original, set the canonical link to your website URL in the story's advanced settings, where available.",
            "Add up to five topics and the featured image.",
        ],
        compliance_warnings=[
            "Medium has rules on AI-assisted writing, including disclosure and reduced distribution. Check the current policy and edit in your own voice.",
        ],
    ),
    dict(
        slug="substack", name="Substack", url="https://substack.com/", category="Newsletter",
        content_format="newsletter", min_words=400, max_words=1000,
        structure="An email: personal opening, one main idea, two to four short sections, useful references, sign-off.",
        audience="Email subscribers who chose to hear from you",
        link_guidance="A few useful references. Email readers dislike link-heavy text.",
        publishing_instructions=[
            "Create a new post, then paste the title, subtitle and body.",
            "Send yourself a test email before publishing.",
            "Choose whether to email subscribers or publish to the web only.",
        ],
        compliance_warnings=["Email only people who subscribed."],
    ),
    dict(
        slug="linkedin", name="LinkedIn", url="https://www.linkedin.com/", category="Professional network",
        content_format="post", min_words=120, max_words=350,
        structure="Plain-text post without Markdown headings: strong first line, short paragraphs, one practical insight, a question or call to action, 3 to 5 hashtags at the end.",
        audience="Professionals in your industry",
        link_guidance="At most one link, only when it adds value.",
        publishing_instructions=[
            "Start a post and paste the text. LinkedIn does not render Markdown.",
            "Check that the first two lines work before the 'see more' cut.",
            "Posts are limited to about 3,000 characters.",
        ],
        compliance_warnings=["Avoid engagement bait and mass-tagging people."],
    ),
    dict(
        slug="tumblr", name="Tumblr", url="https://www.tumblr.com/", category="Microblogging",
        content_format="post", min_words=80, max_words=250,
        structure="A short editorial post with a punchy headline, an image idea and a few tags.",
        audience="Interest communities that enjoy personality and visuals",
        link_guidance="One contextual link where it fits.",
        publishing_instructions=[
            "Create a text post, add the title and body, then attach the image.",
            "Add the suggested tags.",
        ],
        compliance_warnings=["Repeated promotional posts can be marked as spam."],
    ),
    dict(
        slug="quora", name="Quora", url="https://www.quora.com/", category="Q&A",
        content_format="answer", min_words=150, max_words=400,
        structure="List relevant questions in target_questions. The body answers the best one directly in its first sentence, then explains with specifics. It must be useful without any link.",
        audience="People looking for a direct answer",
        link_guidance="Usually none. At most one source link when it is genuinely needed.",
        publishing_instructions=[
            "Search Quora for the suggested questions and choose one that really matches.",
            "Adjust the answer to that exact question before posting.",
            "Disclose your affiliation if you link to your own site.",
        ],
        compliance_warnings=[
            "Promotional or copied answers may be removed.",
            "Include an affiliation disclosure whenever you link to your own website.",
        ],
    ),
    dict(
        slug="reddit", name="Reddit", url="https://www.reddit.com/", category="Community",
        content_format="discussion", min_words=120, max_words=350,
        structure="A discussion starter: the problem, what you learned, specifics, then an open question. No marketing tone. List candidate communities with reasons.",
        audience="Members of specific communities who dislike promotion",
        link_guidance="No link by default. Add one only if the community's rules allow it.",
        publishing_instructions=[
            "Read the rules of each suggested community yourself before posting.",
            "Confirm the community exists and is active. Suggestions are unverified.",
            "Post to one community and reply to comments.",
        ],
        compliance_warnings=[
            "Self-promotion warning: many communities ban links to your own site.",
            "You must verify the subreddit rules manually before posting.",
            "Never post the same text to several communities.",
        ],
    ),
    dict(
        slug="hashnode", name="Hashnode", url="https://hashnode.com/", category="Developer blogging",
        content_format="markdown_article", min_words=600, max_words=1500,
        structure="A technical or educational Markdown article with H2 sections and fenced code where useful. Only suitable for software, data or technology topics.",
        audience="Developers and technical readers",
        link_guidance="Contextual references to docs, sources and the original article.",
        publishing_instructions=[
            "Create a new article and paste the Markdown.",
            "Set the original article URL in the post settings if this is a republished version, where available.",
            "Add the tags and cover image.",
        ],
        compliance_warnings=["Non-technical or promotional posts may be removed.", "Test every code sample."],
    ),
]


def seed(db: Session) -> None:
    """Adds missing platforms without overwriting an administrator's changes."""
    for order, platform in enumerate(PLATFORMS):
        values = {"id": uuid.uuid4(), "sort_order": order, "is_primary": False, "is_enabled": True, **platform}
        db.execute(
            insert(PublishingPlatform).values(**values).on_conflict_do_nothing(index_elements=["slug"])
        )
