# Miss Anatomy: locomo dev model2vec limbo_v4

Git: dd49160
Windows: [4096]

## Recall & Upper Bounds per Window

| Window | Gold | Loaded | Recall (mine) | Runner Recall | Δ | Full Support | Oracle Recall | Zero-Overhead Recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 4096 | 309 | 209 | 0.742 | 0.742 | +0.000 | 0.688 | 0.990 | 0.718 |

## Miss Classification per Window

| Window | hit | pool_rank | no_pool | min_score | total |
|---|---:|---:|---:|---:|---:|
| 4096 | 209 | 97 | 3 | 0 | 309 |

## Miss Kind Share by Question Type

Miss counts (pool_rank / no_pool / min_score), per question type.

| Window | Question type | misses | pool_rank | no_pool | min_score |
|---|---|---:|---:|---:|---:|
| 4096 | 1 | 106 | 54 | 1 | 0 |
| 4096 | 2 | 63 | 6 | 0 | 0 |
| 4096 | 3 | 20 | 10 | 2 | 0 |
| 4096 | 4 | 120 | 27 | 0 | 0 |

## 10 Concrete Miss Examples

### Example 1
- **Question**: q:conv-26:2 (3)
- **Gold node**: loc:conv-26:D1:11
- **Status**: pool_rank
- **Gold text**: I'm keen on counseling or working in mental health - I'd love to support those with similar issues.
- **Rank in pool**: 55
- **Score**: 0.3970
- **Last packed score**: 0.4199
- **Token cost**: 75

### Example 2
- **Question**: q:conv-26:3 (1)
- **Gold node**: loc:conv-26:D2:8
- **Status**: pool_rank
- **Gold text**: Researching adoption agencies — it's been a dream to have a family and give a loving home to kids who need it.
- **Rank in pool**: 229
- **Score**: 0.0000
- **Last packed score**: 0.2084
- **Token cost**: 78

### Example 3
- **Question**: q:conv-26:4 (1)
- **Gold node**: loc:conv-26:D1:5
- **Status**: pool_rank
- **Gold text**: The transgender stories were so inspiring! I was so happy and thankful for all the support. [shares an image: a photo of a dog walking past a wall with a painting of a woman]
- **Rank in pool**: 73
- **Score**: 0.4132
- **Last packed score**: 0.2919
- **Token cost**: 96

### Example 4
- **Question**: q:conv-26:7 (1)
- **Gold node**: loc:conv-26:D3:13
- **Status**: pool_rank
- **Gold text**: Yeah, I'm really lucky to have them. They've been there through everything, I've known these friends for 4 years, since I moved from my home country. Their love and help have been so important especia
- **Rank in pool**: 92
- **Score**: 0.3593
- **Last packed score**: 0.4374
- **Token cost**: 124

### Example 5
- **Question**: q:conv-26:7 (1)
- **Gold node**: loc:conv-26:D2:14
- **Status**: no_pool
- **Gold text**: I'm thrilled to make a family for kids who need one. It'll be tough as a single parent, but I'm up for the challenge!
- **Cosine to query**: 0.3224
- **BM25 rank**: 343
- **Lexical overlap**: 0.000
- **Hop distance from seeds**: None
- **Role**: user
- **Split part**: False
- **Time distance (days)**: n/a

### Example 6
- **Question**: q:conv-26:8 (2)
- **Gold node**: loc:conv-26:D3:1
- **Status**: pool_rank
- **Gold text**: Hey Melanie! How's it going? I wanted to tell you about my school event last week. It was awesome! I talked about my transgender journey and encouraged students to get involved in the LGBTQ community.
- **Rank in pool**: 317
- **Score**: 0.0000
- **Last packed score**: 0.3718
- **Token cost**: 131

### Example 7
- **Question**: q:conv-26:11 (1)
- **Gold node**: loc:conv-26:D3:13
- **Status**: pool_rank
- **Gold text**: Yeah, I'm really lucky to have them. They've been there through everything, I've known these friends for 4 years, since I moved from my home country. Their love and help have been so important especia
- **Rank in pool**: 266
- **Score**: 0.0000
- **Last packed score**: 0.2903
- **Token cost**: 124

### Example 8
- **Question**: q:conv-26:11 (1)
- **Gold node**: loc:conv-26:D4:3
- **Status**: pool_rank
- **Gold text**: Thanks, Melanie! This necklace is super special to me - a gift from my grandma in my home country, Sweden. She gave it to me when I was young, and it stands for love, faith and strength. It's like a r
- **Rank in pool**: 131
- **Score**: 0.3737
- **Last packed score**: 0.2903
- **Token cost**: 124

### Example 9
- **Question**: q:conv-26:14 (3)
- **Gold node**: loc:conv-26:D3:5
- **Status**: pool_rank
- **Gold text**: Thanks Mel! Your kind words mean a lot. Sharing our experiences isn't always easy, but I feel it's important to help promote understanding and acceptance. I've been blessed with loads of love and supp
- **Rank in pool**: 110
- **Score**: 0.0000
- **Last packed score**: 0.5500
- **Token cost**: 144

### Example 10
- **Question**: q:conv-26:15 (1)
- **Gold node**: loc:conv-26:D9:1
- **Status**: pool_rank
- **Gold text**: Hey Caroline, hope all's good! I had a quiet weekend after we went camping with my fam two weekends ago. It was great to unplug and hang with the kids. What've you been up to? Anything fun over the we
- **Rank in pool**: 55
- **Score**: 0.2398
- **Last packed score**: 0.2510
- **Token cost**: 97


## Conclusion

The remaining misses are mostly **X**; methods of kind **Y** could recover at most **Z** points.
