---
title: "What Do You Do With a Finished Experiment?"
date: 2026-12-15
description: "I built an observatory to find out how well a handful of AIs could forecast trouble in small markets on Solana. Does the software need to earn a living once the experiment is over?"
tags: [software, experiments, forecasting]
status: published
---

I can think of quite a few things I'd like to build. The list of things I'd like to maintain is considerably shorter.

I suspect that's true of a fair number of software developers.

One of the nice things about entering a hackathon is that nobody finds it particularly odd that you'd devote a perfectly ridiculous amount of time and effort to building something just to see if you could do it. There's even a date by which you're supposed to be finished.

In December I built [Dead Reckoning](https://deadreckoning.elasticbanana.com/) for the CoinGecko × Superteam Long Tail Solana Hackathon. I had a slight complication with the idea of being finished. At the point where I had the software working, I still didn't know the answer to the question that had interested me enough to build it.

I had to leave it running.

There seemed to be a pretty good supply of people willing to tell me what a cryptocurrency was going to do. I was more interested in finding out whether an AI could tell, ahead of time, which of the little markets on Solana were about to get into trouble. So I built an observatory. It asked for predictions at regular intervals, made a record of them and came back later to see what actually happened.

That little word *later* glosses over one of the few problems in software development for which a faster computer is absolutely no help.

If I want to know what a market will look like three days from now, I can get an opinion on the subject almost immediately. To find out how good an opinion it was takes three days.

In the meantime, I've had three days to think of a better way to ask the question.

## A perfectly good time to quit tinkering

In data engineering I'll go to a fair amount of trouble to make sure I can run a job over again. If I've done something stupid, I can fix it, go back to the original data and see what difference the fix makes.

I can't rerun last Tuesday. I can go back and ask a different question about Tuesday's data, but I'll have to live with the fact that I knew what happened Wednesday when I thought of it.

That's a surprisingly good reason to leave a working piece of software alone for a while. Dead Reckoning went through a feature freeze while the observations and predictions continued to accumulate. If an idea for an improvement is any good, it'll probably still be a good idea when it's time to do the next experiment.

There's an interesting omission in all the precautions I took with this one. Dead Reckoning used cryptographic receipts. Where we had a verified receipt, we could check that the forecasts matched what we'd recorded before we knew the outcome. A perfectly awful forecast can pass that check.

What I couldn't do was commit myself in advance to every sentence I'd eventually write about the results.

For instance, I could tell you the AIs got better scores than one of the simple rules I used for comparison. That's true. They were more conservative about the odds of something unusual happening, which helped their scores against that particular rule. It didn't establish that they could pick out the markets headed for trouble.

A much less flattering comparison was with a running estimate of how often the thing had happened so far. Even with a good deal of material to work with, I couldn't demonstrate a reliable improvement over that. I don't know how well some other model, with different information, might do. I know what I got for my trouble this time.

Now suppose I'd spent the same time building a service to sell you those forecasts. Which of those two paragraphs do you suppose I'd be tempted to put on the home page?

## The cost of keeping it

I [wrote a while back](/notes/after-35-years-of-software-development/) about having more fun developing software than I'd had in years. One of the things I mentioned was being able to indulge ideas that might never turn into commercial products.

I was thinking mostly about how much easier it had gotten to start a project. There's quite a bit to be said for being able to finish one, too.

Take a subscription. Even if I could make enough money selling subscriptions to pay all the bills associated with running the software, I'd still owe somebody a forecast next Tuesday. And the Tuesday after that. That's a perfectly reasonable arrangement if the business I want to be in is supplying forecasts.

What I wanted to do was find out how good they were.

I'd have been interested in that question even if the whole thing had run on a computer sitting under a desk and the only person who ever saw the results was me. One of the advantages of doing it for a hackathon is that I had to figure out how to explain to somebody else what I'd learned. That gets a little awkward when you've gone to considerable lengths to build something that can't demonstrate an advantage over a very simple calculation.

I'm quite satisfied with the engineering involved in getting that answer. I'd be a good deal less satisfied if I'd saved myself the trouble and simply expressed an opinion about how well I thought the AIs would do. I could have done that before I wrote a line of code.

I'd like to keep the results. As for running another experiment, there's a question I'd want to answer first.

If I didn't already have the software, would I be interested enough in the next question to build it?
