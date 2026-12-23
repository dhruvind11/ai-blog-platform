import { Link } from 'react-router'
import { ArticleList } from '@/components/ArticleList'
import { PageHeader } from '@/components/common'
import { Button } from '@/components/ui/button'

export default function Blogs() {
  return (
    <>
      <PageHeader title="All Blogs" />
      <ArticleList
        to={(article) => `/writer?article=${article.id}`}
        action={(article) =>
          article.status === 'approved' && (
            <Button asChild size="sm" variant="outline">
              <Link to={`/platforms?article=${article.id}`}>Platforms</Link>
            </Button>
          )
        }
      />
    </>
  )
}
