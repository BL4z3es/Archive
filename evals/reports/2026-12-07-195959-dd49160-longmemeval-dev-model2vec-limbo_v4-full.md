# Miss Anatomy: longmemeval dev model2vec limbo_v4

Git: dd49160
Windows: [4096, 8192, 16384, 32768]

## Recall & Upper Bounds per Window

| Window | Gold | Loaded | Recall | Full Support | Oracle Recall | Zero-Overhead Recall |
|---|---:|---:|---:|---:|---:|---:|
| 4096 | 192 | 133 | 0.693 | 0.649 | 0.974 | 0.703 |
| 8192 | 192 | 155 | 0.807 | 0.766 | 0.974 | 0.807 |
| 16384 | 192 | 175 | 0.911 | 0.883 | 0.984 | 0.911 |
| 32768 | 192 | 180 | 0.938 | 0.915 | 1.000 | 0.943 |

## Miss Classification (from CSV)

See CSV for per-gold rows. Summary:

## 10 Concrete Miss Examples

### Example 1
- **Question**: q:e47becba (single-session-user)
- **Gold node**: lme:e47becba:51:answer_280352e9:4
- **Status**: pool_rank
- **Gold text**: I graduated with a degree in Business Administration, which has definitely helped me in my new role. Do you have any advice on how to stay organized when it comes to paperwork and documentation, espec
- **Rank in pool**: 53
- **Score**: 0.3803
- **Last packed score**: 0.1952
- **Token cost**: 144

### Example 2
- **Question**: q:e47becba (single-session-user)
- **Gold node**: lme:e47becba:51:answer_280352e9:5
- **Status**: pool_rank
- **Gold text**: Congratulations on your degree in Business Administration! That's a great foundation for your new role.

Staying organized with paperwork and documentation is crucial, especially when it comes to trac
- **Rank in pool**: 167
- **Score**: 0.1042
- **Last packed score**: 0.1952
- **Token cost**: 492

### Example 3
- **Question**: q:e47becba (single-session-user)
- **Gold node**: lme:e47becba:51:answer_280352e9:5#p2
- **Status**: pool_rank
- **Gold text**: **Set reminders**: Schedule regular reminders to review and submit expense reports, ensuring you don't miss deadlines or forget to file important documents.

7.

**Centralize your documentation**: Des
- **Rank in pool**: 160
- **Score**: 0.1105
- **Last packed score**: 0.1952
- **Token cost**: 430

### Example 4
- **Question**: q:5d3d2817 (single-session-user)
- **Gold node**: lme:5d3d2817:26:answer_235eb6fb:4
- **Status**: pool_rank
- **Gold text**: I've used Trello in my previous role as a marketing specialist at a small startup and I'm familiar with its features. But I'm interested in exploring other options as well. Could you tell me more abou
- **Rank in pool**: 233
- **Score**: 0.0000
- **Last packed score**: 0.2333
- **Token cost**: 149

### Example 5
- **Question**: q:dccbc061 (single-session-user)
- **Gold node**: lme:dccbc061:17:answer_8f276838:0
- **Status**: pool_rank
- **Gold text**: I'm trying to find some books on synchronicity and its connection to spirituality. Can you recommend some titles or authors? By the way, I've been reading a lot about Buddhism lately, which is a big s
- **Rank in pool**: 172
- **Score**: 0.0000
- **Last packed score**: 0.1127
- **Token cost**: 148

### Example 6
- **Question**: q:60d45044 (single-session-user)
- **Gold node**: lme:60d45044:32:answer_9cddca88:4
- **Status**: pool_rank
- **Gold text**: I was thinking of making some Japanese-style dishes with my favorite Japanese short-grain rice. Do you have any simple recipes that pair well with it? Maybe something with grilled chicken or vegetable
- **Rank in pool**: 173
- **Score**: 0.0000
- **Last packed score**: 0.3889
- **Token cost**: 125

### Example 7
- **Question**: q:577d4d32 (single-session-user)
- **Gold node**: lme:577d4d32:41:answer_0dd4d99a:4
- **Status**: pool_rank
- **Gold text**: I've heard that this book is a great choice for a evening read, something to unwind with after a long day. Speaking of unwinding, I've been trying to establish a better evening routine, stopping work 
- **Rank in pool**: 201
- **Score**: 0.0000
- **Last packed score**: 0.2292
- **Token cost**: 192

### Example 8
- **Question**: q:76d63226 (single-session-user)
- **Gold node**: lme:76d63226:8:answer_bbdc7b0a:4
- **Status**: pool_rank
- **Gold text**: I actually just set up my new Samsung 55-inch 4K smart TV on Saturday, and I spent a lot of time hiding the cables behind the TV. I used a combination of cable ties and cable clips to keep everything 
- **Rank in pool**: 257
- **Score**: 0.0000
- **Last packed score**: 0.2441
- **Token cost**: 174

### Example 9
- **Question**: q:6d550036 (multi-session)
- **Gold node**: lme:6d550036:16:answer_ec904b3c_4:0
- **Status**: no_pool
- **Gold text**: I'm looking for some help with data visualization tools. I recently participated in a case competition hosted by a consulting firm, where we had to analyze a business case and present our recommendati
- **Cosine to query**: 0.2177
- **BM25 rank**: 413
- **Lexical overlap**: 0.015
- **Hop distance from seeds**: 4
- **Role**: user
- **Split part**: False
- **Time distance (days)**: 6.3

### Example 10
- **Question**: q:6d550036 (multi-session)
- **Gold node**: lme:6d550036:39:answer_ec904b3c_2:2
- **Status**: pool_rank
- **Gold text**: I've been working on a solo project for my Data Mining class, and I'm really interested in applying some of these techniques to my customer purchase data. I'm trying to identify patterns and trends, a
- **Rank in pool**: 342
- **Score**: 0.0000
- **Last packed score**: 0.1146
- **Token cost**: 171


## Conclusion

The remaining misses are mostly **X**; methods of kind **Y** could recover at most **Z** points.
