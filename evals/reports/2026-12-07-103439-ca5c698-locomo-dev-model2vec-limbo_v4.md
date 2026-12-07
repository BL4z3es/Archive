# Miss Anatomy: locomo dev model2vec limbo_v4

Git: ca5c698
Windows: [4096]

## Recall & Upper Bounds per Window

| Window | Gold | Loaded | Recall | Full Support | Oracle Recall | Zero-Overhead Recall |
|---|---:|---:|---:|---:|---:|---:|
| 4096 | 309 | 209 | 0.676 | 0.689 | 0.990 | 0.718 |

## Miss Classification (from CSV)

See CSV for per-gold rows. Summary:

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
